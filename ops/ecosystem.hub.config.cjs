// Independent CYBRA Hub PM2 app: use this separate ecosystem file.
// Do NOT run nohup concurrently. The Python supervisor also locks its state.
const path=require('node:path');
const root=path.resolve(__dirname,'..');
module.exports={
 apps:[{
   name:'cybra-hub-ledger',
   cwd:root,
   script:path.join(root,'ops','cybra_hub_supervisor.py'),
   interpreter:process.env.CYBRA_PYTHON||'python3',
   args:['loop','--env-file',path.join(root,'ops','hub-runtime.env'),'--runner','pm2'],
   env:{PYTHONDONTWRITEBYTECODE:'1'},
   autorestart:true,
   restart_delay:10000,
   min_uptime:10000,
   max_restarts:20,
   max_memory_restart:'180M',
   instances:1,
   exec_mode:'fork',
   merge_logs:true,
   time:true,
 },{
   name:'cybra-hub-panel',
   cwd:root,
   script:path.join(root,'ops','cybra_hub_local_panel.py'),
   interpreter:process.env.CYBRA_PYTHON||'python3',
   args:['--env-file',path.join(root,'ops','hub-runtime.env')],
   env:{PYTHONDONTWRITEBYTECODE:'1'},
   autorestart:true,
   restart_delay:10000,
   max_memory_restart:'70M',
   instances:1,
   exec_mode:'fork',
   merge_logs:true,
   time:true,
 }]
};
