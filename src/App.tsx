/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { FileSpreadsheet, FolderOpen, Layers } from 'lucide-react';

const ACTIONS = [
  { label: 'Abrir Projeto', icon: FolderOpen },
  { label: 'Importar CSV', icon: FileSpreadsheet },
  { label: 'Gerenciar Patches', icon: Layers },
] as const;

export default function App() {
  return (
    <main className="min-h-screen bg-[#0f1115] text-[#e6e6e6] flex items-center justify-center px-6 py-12">
      <div className="w-full max-w-md text-center">
        <header className="mb-8">
          <h1 className="text-3xl font-bold tracking-tight text-white">
            FIFA 14 Studio
          </h1>
          <p className="mt-2 text-sm text-[#9ca3af]">
            Editor seguro para FIFA 14 (PC)
          </p>
        </header>

        <section
          aria-label="Ações principais"
          className="rounded-xl border border-[#232732] bg-[#161922] p-6 shadow-2xl"
        >
          <div className="flex flex-col gap-3">
            {ACTIONS.map(({ label, icon: Icon }) => (
              <button
                key={label}
                type="button"
                disabled
                className="flex w-full items-center justify-center gap-2.5 rounded-lg border border-[#2b303e] bg-[#1d212d] px-4 py-3 text-sm font-medium text-[#7b8394] cursor-not-allowed opacity-75"
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                <span>{label}</span>
              </button>
            ))}
          </div>
        </section>
      </div>
    </main>
  );
}
