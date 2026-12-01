// Direct MCP get_benchmark_series call against the installed extension, plus the hash of the exact file the
// Benchmark Viewer renders (media/mprr-series.json). Usage: node series-probe.js <extensionDir>
const { spawn } = require('node:child_process');
const { readFileSync } = require('node:fs');
const { createHash } = require('node:crypto');
const path = require('node:path');
const ext = process.argv[2];
const viewerSeries = JSON.parse(readFileSync(path.join(ext, 'media', 'mprr-series.json'), 'utf8'));
const viewerHash = createHash('sha256').update(JSON.stringify(viewerSeries)).digest('hex');
const child = spawn(process.execPath, [path.join(ext, 'out', 'mcp', 'runBenchmarkActorMcpServer.js')], { stdio: ['pipe', 'pipe', 'ignore'] });
let buf = '';
const timer = setTimeout(() => { console.log(JSON.stringify({ error: 'timeout' })); child.kill(); process.exit(2); }, 20000);
child.stdout.on('data', d => {
    buf += d;
    let i;
    while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 1);
        let msg; try { msg = JSON.parse(line); } catch { continue; }
        if (msg.id === 2) {
            const env = JSON.parse(msg.result.content[0].text);
            console.log(JSON.stringify({ direct: { schema: env.schema, points: env.points, seriesHash: env.seriesHash },
                viewerSourceSha256: viewerHash, match: env.seriesHash === viewerHash }));
            clearTimeout(timer); child.kill(); process.exit(env.seriesHash === viewerHash ? 0 : 1);
        }
    }
});
const send = m => child.stdin.write(JSON.stringify(m) + '\n');
send({ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'series-probe', version: '1' } } });
send({ jsonrpc: '2.0', method: 'notifications/initialized' });
send({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 'get_benchmark_series', arguments: {} } });
