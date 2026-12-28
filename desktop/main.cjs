/**
 * Processo principal do Electron para o FIFA 14 Studio (Windows).
 *
 * Responsabilidades:
 *   1. Iniciar o backend empacotado (fifa14-backend.exe) em 127.0.0.1:8000.
 *   2. Aguardar /api/health ficar disponível.
 *   3. Abrir a janela nativa carregando http://127.0.0.1:8000/ (API + React).
 *   4. Encerrar o processo do backend com segurança ao fechar o app.
 */

const { app, BrowserWindow, dialog } = require('electron');
const { spawn } = require('node:child_process');
const http = require('node:http');
const path = require('node:path');
const fs = require('node:fs');

const BACKEND_PORT = 8000;
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`;
let backendProcess = null;
let mainWindow = null;

function waitForHealth(timeoutMs = 30000) {
  const startedAt = Date.now();
  return new Promise((resolve, reject) => {
    const check = () => {
      const req = http.get(`${BACKEND_URL}/api/health`, (res) => {
        res.resume();
        if (res.statusCode === 200) {
          resolve();
        } else {
          retry();
        }
      });
      req.on('error', retry);
      req.setTimeout(1500, () => {
        req.destroy();
        retry();
      });
    };

    const retry = () => {
      if (Date.now() - startedAt > timeoutMs) {
        reject(new Error('O servidor interno não respondeu dentro do tempo limite.'));
        return;
      }
      setTimeout(check, 400);
    };

    check();
  });
}

function startBackend() {
  const isPackaged = app.isPackaged;
  const userDataDir = path.join(app.getPath('documents'), 'FIFA 14 Studio');
  fs.mkdirSync(userDataDir, { recursive: true });

  const backendExe = isPackaged
    ? path.join(process.resourcesPath, 'backend', 'fifa14-backend.exe')
    : path.join(__dirname, '..', 'backend', 'dist', 'fifa14-backend.exe');

  const distDir = isPackaged
    ? path.join(process.resourcesPath, 'dist')
    : path.join(__dirname, '..', 'dist');

  const workerDir = isPackaged
    ? path.join(process.resourcesPath, 't3db_worker')
    : path.join(__dirname, '..', 'scripts', 't3db_worker');

  if (!fs.existsSync(backendExe)) {
    throw new Error(`Executável do backend não encontrado em: ${backendExe}`);
  }

  backendProcess = spawn(backendExe, [], {
    windowsHide: true,
    env: {
      ...process.env,
      FIFA14_HOST: '127.0.0.1',
      FIFA14_PORT: String(BACKEND_PORT),
      FIFA14_STUDIO_DATA_DIR: userDataDir,
      FIFA14_DIST_DIR: distDir,
      FIFA14_WORKER_DIR: workerDir,
    },
    stdio: 'ignore',
  });

  backendProcess.on('error', (err) => {
    dialog.showErrorBox('FIFA 14 Studio', `Erro ao iniciar o servidor interno:\n${err.message}`);
  });
}

function stopBackend() {
  if (!backendProcess || backendProcess.killed) return;
  try {
    if (process.platform === 'win32' && backendProcess.pid) {
      spawn('taskkill', ['/pid', String(backendProcess.pid), '/f', '/t'], { windowsHide: true });
    } else {
      backendProcess.kill('SIGTERM');
    }
  } catch {
    // Ignora erros ao encerrar processo já finalizado
  }
  backendProcess = null;
}

async function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1360,
    height: 860,
    minWidth: 960,
    minHeight: 620,
    title: 'FIFA 14 Studio',
    backgroundColor: '#0f1115',
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  await mainWindow.loadURL(BACKEND_URL);
  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.whenReady().then(async () => {
  try {
    startBackend();
    await waitForHealth();
    await createMainWindow();
  } catch (err) {
    dialog.showErrorBox(
      'FIFA 14 Studio — Erro ao iniciar',
      err instanceof Error ? err.message : String(err),
    );
    stopBackend();
    app.quit();
  }
});

app.on('before-quit', stopBackend);
app.on('window-all-closed', () => {
  stopBackend();
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
