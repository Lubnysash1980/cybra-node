// CYBRA — об'єднаний конфіг (infrastructure + business)
// Запуск: pm2 start ecosystem.config.js
const fs = require('node:fs');
const CYBRA = process.env.CYBRA_HOME || __dirname;

const configuredApps = [
    // ═══════ INFRASTRUCTURE (пристрій 1) ═══════
    { name: 'cybra-core',       script: `${CYBRA}/core/autonomous-core.js`,              max_memory_restart: '100M', autorestart: true },
    { name: 'cybra-autogit',    script: `${CYBRA}/bin/wrappers/run_autogit.sh`,          interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'cybra-dump',       script: `${CYBRA}/bin/wrappers/run_dump.sh`,             interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'cybra-manifest',   script: `${CYBRA}/bin/wrappers/run_manifest.sh`,         interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'cybra-reaper',     script: `${CYBRA}/bin/wrappers/run_reaper.sh`,           interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'cybra-stage',      script: `${CYBRA}/bin/wrappers/run_stage_analytics.sh`,  interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'cybra-locate',     script: `${CYBRA}/modules/cybra-locate/bin/scan_daemon.sh`, interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'cybra-sync',       script: `${CYBRA}/modules/cybra-sync/bin/sync_daemon.sh`,   interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'redis',            script: 'redis-server',                                   interpreter: 'none', max_memory_restart: '65M', autorestart: true },

    // ═══════ BUSINESS — TAXI MODULES (пристрій 2) ═══════
    { name: 'taxi-events',      script: `${CYBRA}/bin/cybra_taxi_events.py`,              interpreter: 'python3', max_memory_restart: '65M', autorestart: true },
    { name: 'level-tracker',    script: `${CYBRA}/cybra_level_tracker.sh`,                interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'menu-worker',      script: `${CYBRA}/parliament_menu_worker.sh`,             interpreter: 'bash', max_memory_restart: '65M', autorestart: true },
    { name: 'parliament',       script: `${CYBRA}/parliament_executor_v6.py`,             interpreter: 'python3', max_memory_restart: '80M', autorestart: true },

    // ═══════ NEURO / SYS (пристрій 2) ═══════
    { name: 'cybra-neuro-ctrl',     script: `${CYBRA}/bin/cybra_neuro_controller.py`,        interpreter: 'python3', max_memory_restart: '80M', autorestart: true },
    { name: 'cybra-evolution-ctrl', script: `${CYBRA}/bin/cybra_evolution_controller.py`,    interpreter: 'python3', max_memory_restart: '80M', autorestart: true },

    // ═══════ BUSINESS — API / core (пристрій 2) ═══════
    { name: 'cybra-api',        script: `${CYBRA}/api/run.sh`,                             interpreter: 'bash', max_memory_restart: '100M', autorestart: true },
    { name: 'cybra-monolith',   script: `${CYBRA}/bin/cybra-monolith.py`,                  interpreter: 'python3', max_memory_restart: '100M', autorestart: true },

    // ═══════ CONTROLLER (пристрій 1) ═══════
    { name: 'cybra-ctl-v2',     script: `${CYBRA}/cybra-controller-v2.sh`,                 interpreter: 'bash', max_memory_restart: '50M', autorestart: true },
];

const missingApps = configuredApps.filter((app) => app.script !== 'redis-server' && !fs.existsSync(app.script));
if (process.env.CYBRA_STRICT_PM2 === '1' && missingApps.length) {
  throw new Error('Missing PM2 entrypoints: ' + missingApps.map(app => app.name + ': ' + app.script).join(', '));
}

const apps = configuredApps.filter((app) => {
  const exists = app.script === 'redis-server' || fs.existsSync(app.script);
  if (!exists) {
    console.warn(`[CYBRA PM2] Пропущено "${app.name}": файл не знайдено — ${app.script}`);
  }
  return exists;
});

module.exports = { apps };
