/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import express, { Request, Response } from 'express';
import path from 'path';
import { spawn } from 'child_process';
import http from 'http';
import { createServer as createViteServer } from 'vite';

async function startServer() {
  const app = express();
  const PORT = parseInt(process.env.PORT || '3000', 10);

  const PYTHON_PORT = parseInt(process.env.PYTHON_PORT || '8000', 10);

  console.log("Starting Python MySQL backend process on port " + PYTHON_PORT + "...");
  // Use 'python' on Windows, 'python3' on Unix-like systems
  const pythonCmd = process.platform === 'win32' ? 'python' : 'python3';
  const pythonProcess = spawn(pythonCmd, ['server.py'], {
    env: { ...process.env, PYTHON_PORT: String(PYTHON_PORT) }
  });

  pythonProcess.stdout.on('data', (data) => {
    console.log(`[Python MySQL Log]: ${data.toString().trim()}`);
  });

  pythonProcess.stderr.on('data', (data) => {
    console.error(`[Python MySQL Error]: ${data.toString().trim()}`);
  });

  pythonProcess.on('close', (code) => {
    console.log(`Python backend process exited with code ${code}`);
  });

  // Handle server shutdown to clean up active spawned process
  process.on('exit', () => {
    pythonProcess.kill();
  });
  process.on('SIGINT', () => {
    pythonProcess.kill();
    process.exit();
  });
  process.on('SIGTERM', () => {
    pythonProcess.kill();
    process.exit();
  });

  // Reverse proxy forwarding function and header handling
  const proxyToPython = (req: Request, res: Response) => {
    const options = {
      hostname: '127.0.0.1',
      port: PYTHON_PORT,
      path: req.originalUrl || req.url,
      method: req.method,
      headers: req.headers,
    };

    const proxyReq = http.request(options, (proxyRes) => {
      res.writeHead(proxyRes.statusCode || 200, proxyRes.headers);
      proxyRes.pipe(res, { end: true });
    });

    req.pipe(proxyReq, { end: true });

    proxyReq.on('error', (err) => {
      console.error('Failed to proxy request to Python MySQL backend:', err);
      if (!res.headersSent) {
        res.status(500).json({ error: 'Core database service is starting up... please reload.' });
      }
    });
  };

  // Match and forward API paths
  app.all('/api/*', (req, res) => {
    proxyToPython(req, res);
  });

  // Serve the assets/images directory directly under both dev and prod at /assets/images
  app.use('/assets/images', express.static(path.join(process.cwd(), 'src/assets/images')));

  // Vite development or production web assets serving
  if (process.env.NODE_ENV !== 'production') {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.join(process.cwd(), 'dist');
    app.use(express.static(distPath));
    app.get('*', (req: Request, res: Response) => {
      res.sendFile(path.join(distPath, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`🚀 Node HTTP Gateway actively listening at http://0.0.0.0:${PORT}`);
  });
}

startServer().catch((err) => {
  console.error('Node Gateway Server failed:', err);
  process.exit(1);
});
