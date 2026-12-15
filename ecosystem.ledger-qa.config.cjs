module.exports = { apps: [{
  name: 'cybra-ledger-qa',
  cwd: __dirname,
  script: 'qa/run-ledger-loop.sh',
  interpreter: 'bash',
  instances: 1,
  autorestart: true,
  stop_exit_codes: [75],
  restart_delay: 10000
}] };
