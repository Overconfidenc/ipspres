const fs = require('fs');
const http = require('http');
const path = require('path');

function startFixtureServer(root) {
  const base = path.resolve(root);
  const server = http.createServer(function (req, res) {
    const url = new URL(req.url, 'http://127.0.0.1');
    const requestPath = decodeURIComponent(url.pathname);
    const relative = requestPath === '/' ? 'index.html' : requestPath.replace(/^\/+/, '');
    const file = path.resolve(base, relative);
    if (file !== base && !file.startsWith(base + path.sep)) {
      res.writeHead(403);
      res.end('forbidden');
      return;
    }
    fs.readFile(file, function (err, data) {
      if (err) {
        res.writeHead(404);
        res.end('not found');
        return;
      }
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      res.end(data);
    });
  });
  return new Promise(function (resolve) {
    server.listen(0, '127.0.0.1', function () {
      const address = server.address();
      resolve({ server: server, origin: 'http://127.0.0.1:' + address.port });
    });
  });
}

module.exports = { startFixtureServer };
