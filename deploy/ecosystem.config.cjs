const path = require('node:path');
const root = path.resolve(__dirname, '..');
const selected = (names) => Object.fromEntries(names.filter(name => process.env[name] !== undefined).map(name => [name, process.env[name]]));
const common = { instances: 1, exec_mode: 'fork', autorestart: true, watch: false, restart_delay: 3000, kill_timeout: 10000 };

module.exports = {
  apps: [
    {
      ...common, name: 'luxiango-chelaile', cwd: path.join(root, 'chelaile-api-server'),
      script: 'dist/api/server.js', interpreter: process.execPath,
      env: { ...selected(['API_KEY']), HOST: '127.0.0.1', PORT: '8787', DATA_DIR: path.join(root, 'chelaile-api-server/data'), LOG_REQUESTS: 'false' },
    },
    {
      ...common, name: 'luxiango-agents', cwd: path.join(root, 'agents'),
      script: process.env.PYTHON_BIN || path.join(root, 'agents/.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python'),
      interpreter: 'none', args: ['-m', 'uvicorn', 'luxiango_agents.main:app', '--host', '127.0.0.1', '--port', '8000'],
      env: selected(['AGENT_API_TOKEN', 'MODEL_BASE_URL', 'MODEL_NAME', 'MODEL_API_KEY', 'CHELAILE_BASE_URL', 'CHELAILE_API_KEY',
        'MAX_BODY_BYTES', 'MAX_HISTORY_MESSAGES', 'MAX_MESSAGE_CHARS', 'MAX_CONTEXT_CHARS', 'MAX_TOOL_CALLS', 'MAX_PLANNING_STEPS', 'MAX_OUTPUT_TOKENS',
        'MAX_CONCURRENT_REQUESTS', 'MAX_PENDING_INPUTS', 'HUMAN_INPUT_TTL_SECONDS', 'REQUEST_TIMEOUT_SECONDS', 'PROVIDER_TIMEOUT_SECONDS',
        'TENCENT_MAP_ENABLED', 'TENCENT_MAP_KEY', 'TENCENT_MAP_TIMEOUT_SECONDS', 'TENCENT_MAP_BUDGET_SECONDS',
        'REDIS_HOST', 'REDIS_PORT', 'REDIS_PASSWORD', 'REDIS_DATABASE', 'REDIS_NAMESPACE']),
    },
    {
      ...common, name: 'luxiango-backend', cwd: path.join(root, 'backend'),
      script: process.env.JAVA_BIN || 'java', interpreter: 'none',
      args: ['-jar', 'target/luxiango-backend-0.1.0.jar'],
      env: { ...selected(['AGENT_BASE_URL', 'AGENT_API_TOKEN', 'MYSQL_URL', 'MYSQL_USER', 'MYSQL_PASSWORD', 'REDIS_HOST', 'REDIS_PORT', 'REDIS_PASSWORD', 'REDIS_DATABASE', 'REDIS_NAMESPACE', 'ADMIN_BOOTSTRAP_USERNAME', 'ADMIN_BOOTSTRAP_PASSWORD', 'COOKIE_SECURE', 'WECHAT_APP_ID', 'WECHAT_APP_SECRET', 'WECHAT_BASE_URL', 'WECHAT_CODE_ENV', 'WECHAT_CODE_CHECK_PATH', 'CHELAILE_BASE_URL', 'CHELAILE_API_KEY',
        'MAX_BODY_BYTES', 'MAX_HISTORY_MESSAGES', 'MAX_MESSAGE_CHARS', 'MAX_CONTEXT_CHARS', 'MAX_CONCURRENT_REQUESTS', 'REQUEST_TIMEOUT']), SERVER_ADDRESS: '127.0.0.1', SERVER_PORT: '8080' },
    },
  ],
};
