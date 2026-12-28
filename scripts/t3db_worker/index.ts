/**
 * Worker CLI para leitura e edição segura de bancos t3db do FIFA 14 (fifa_ng_db.db)
 * usando a API real e tipada de `fifa-t3db@0.0.2`.
 *
 * Exports reais verificados em `fifa-t3db@0.0.2/index.d.ts`:
 *   - openFifaDatabase(input: OpenFifaDatabaseInput): FifaDatabase
 *   - openEditableFifaDatabase(input: OpenFifaDatabaseInput): FifaDatabaseEditor
 *   - FifaDatabaseError
 *   - parseMetadataXml(metadataXml: string): FifaDatabaseSchema
 *
 * Requisito de runtime da lib: Node.js >= 24 (conforme package.json da fifa-t3db@0.0.2).
 *
 * Uso:
 *   node --loader ts-node/esm index.ts <caminho-para-input.json>
 */

import fs from 'node:fs';
import path from 'node:path';
import {
  FifaDatabaseError,
  openEditableFifaDatabase,
  openFifaDatabase,
  type FifaCompositeKey,
  type FifaDatabaseEditor,
  type FifaRowChanges,
  type FifaValue,
} from 'fifa-t3db';

type EditOp =
  | { op: 'update_row'; table: string; key: Record<string, unknown>; values: Record<string, unknown> }
  | { op: 'insert_row'; table: string; values: Record<string, unknown> }
  | { op: 'delete_row'; table: string; key: Record<string, unknown> };

interface WorkerPayload {
  command:
    | 'read_table'
    | 'get_key_definition'
    | 'update_row'
    | 'insert_row'
    | 'delete_row'
    | 'serialize'
    | 'apply_batch';
  dbPath: string;
  metaPath: string;
  table?: string;
  key?: Record<string, unknown>;
  values?: Record<string, unknown>;
  edits?: EditOp[];
  outPath?: string;
}

function printJson(payload: unknown): void {
  process.stdout.write(`${JSON.stringify(payload)}\n`);
}

function fail(message: string): never {
  printJson({ ok: false, error: message });
  process.exit(1);
}

function toFifaRecord(input: Record<string, unknown>, context: string): Record<string, FifaValue> {
  const out: Record<string, FifaValue> = {};
  for (const [k, v] of Object.entries(input)) {
    if (typeof v === 'number' || typeof v === 'string') {
      out[k] = v;
    } else {
      throw new Error(
        `Valor inválido em ${context}.${k}: fifa-t3db aceita apenas number ou string (recebido ${typeof v}).`,
      );
    }
  }
  return out;
}

function readInputs(dbPath: string, metaPath: string): { database: Uint8Array; metadataXml: string } {
  if (!dbPath || !fs.existsSync(dbPath)) {
    throw new Error(`Arquivo de banco não encontrado: ${dbPath}`);
  }
  if (!metaPath || !fs.existsSync(metaPath)) {
    throw new Error(`Arquivo XML de metadados não encontrado: ${metaPath}`);
  }
  const dbBuffer = fs.readFileSync(dbPath);
  const database = new Uint8Array(dbBuffer.buffer, dbBuffer.byteOffset, dbBuffer.byteLength);
  const metadataXml = fs.readFileSync(metaPath, 'utf-8');
  return { database, metadataXml };
}

function writeSerialized(editor: FifaDatabaseEditor, outPath: string): number {
  const bytes = editor.serialize();
  const resolvedOut = path.resolve(outPath);
  fs.mkdirSync(path.dirname(resolvedOut), { recursive: true });
  fs.writeFileSync(resolvedOut, Buffer.from(bytes.buffer, bytes.byteOffset, bytes.byteLength));
  return bytes.byteLength;
}

function applySingleEdit(editor: FifaDatabaseEditor, edit: EditOp): unknown {
  switch (edit.op) {
    case 'update_row': {
      const key: FifaCompositeKey = toFifaRecord(edit.key, 'key');
      const changes: FifaRowChanges = toFifaRecord(edit.values, 'values');
      return editor.updateRow(edit.table, key, changes);
    }
    case 'insert_row': {
      const row = toFifaRecord(edit.values, 'values');
      return editor.insertRow(edit.table, row);
    }
    case 'delete_row': {
      const key: FifaCompositeKey = toFifaRecord(edit.key, 'key');
      return editor.deleteRow(edit.table, key);
    }
    default: {
      throw new Error(`Operação desconhecida em edits: ${String((edit as { op?: unknown }).op)}`);
    }
  }
}

async function main(): Promise<void> {
  const inputFile = process.argv[2];
  if (!inputFile) {
    fail('Caminho do arquivo JSON de entrada não informado.');
  }
  if (!fs.existsSync(inputFile)) {
    fail(`Arquivo JSON de entrada não encontrado: ${inputFile}`);
  }

  const payload = JSON.parse(fs.readFileSync(inputFile, 'utf-8')) as WorkerPayload;
  const { command, dbPath, metaPath, table, key, values, edits, outPath } = payload;

  switch (command) {
    case 'read_table': {
      if (!table) fail('Campo "table" é obrigatório para read_table.');
      const db = openFifaDatabase(readInputs(dbPath, metaPath));
      const data = db.readTable(table);
      printJson({ ok: true, data: { info: data.info, rows: data.rows } });
      return;
    }

    case 'get_key_definition': {
      if (!table) fail('Campo "table" é obrigatório para get_key_definition.');
      const editor = openEditableFifaDatabase(readInputs(dbPath, metaPath));
      const keyDef = editor.getKeyDefinition(table);
      printJson({ ok: true, data: keyDef });
      return;
    }

    case 'update_row': {
      if (!table || !key || !values) {
        fail('Campos "table", "key" e "values" são obrigatórios para update_row.');
      }
      const editor = openEditableFifaDatabase(readInputs(dbPath, metaPath));
      const updated = applySingleEdit(editor, { op: 'update_row', table, key, values });
      const bytesWritten = outPath ? writeSerialized(editor, outPath) : 0;
      printJson({
        ok: true,
        data: { op: 'update_row', table, row: updated, outPath: outPath ?? null, bytesWritten },
      });
      return;
    }

    case 'insert_row': {
      if (!table || !values) {
        fail('Campos "table" e "values" são obrigatórios para insert_row.');
      }
      const editor = openEditableFifaDatabase(readInputs(dbPath, metaPath));
      const inserted = applySingleEdit(editor, { op: 'insert_row', table, values });
      const bytesWritten = outPath ? writeSerialized(editor, outPath) : 0;
      printJson({
        ok: true,
        data: { op: 'insert_row', table, row: inserted, outPath: outPath ?? null, bytesWritten },
      });
      return;
    }

    case 'delete_row': {
      if (!table || !key) {
        fail('Campos "table" e "key" são obrigatórios para delete_row.');
      }
      const editor = openEditableFifaDatabase(readInputs(dbPath, metaPath));
      const deleted = applySingleEdit(editor, { op: 'delete_row', table, key });
      const bytesWritten = outPath ? writeSerialized(editor, outPath) : 0;
      printJson({
        ok: true,
        data: { op: 'delete_row', table, row: deleted, outPath: outPath ?? null, bytesWritten },
      });
      return;
    }

    case 'serialize': {
      if (!outPath) fail('Campo "outPath" é obrigatório para serialize.');
      const editor = openEditableFifaDatabase(readInputs(dbPath, metaPath));
      if (Array.isArray(edits)) {
        for (const edit of edits) {
          applySingleEdit(editor, edit);
        }
      }
      const bytesWritten = writeSerialized(editor, outPath);
      printJson({ ok: true, data: { outPath: path.resolve(outPath), bytesWritten } });
      return;
    }

    case 'apply_batch': {
      if (!outPath) fail('Campo "outPath" é obrigatório para apply_batch.');
      if (!Array.isArray(edits)) fail('Campo "edits" deve ser uma lista para apply_batch.');
      const editor = openEditableFifaDatabase(readInputs(dbPath, metaPath));
      for (const edit of edits) {
        applySingleEdit(editor, edit);
      }
      const bytesWritten = writeSerialized(editor, outPath);
      printJson({
        ok: true,
        data: { outPath: path.resolve(outPath), bytesWritten, applied: edits.length },
      });
      return;
    }

    default:
      fail(`Comando inválido: ${String(command)}`);
  }
}

main().catch((err: unknown) => {
  if (err instanceof FifaDatabaseError) {
    fail(`[FifaDatabaseError] ${err.message}`);
  }
  const message = err instanceof Error ? err.message : String(err);
  fail(message);
});
