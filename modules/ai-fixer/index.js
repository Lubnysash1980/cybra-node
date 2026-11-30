const path = require('path');
const { execFileSync } = require('child_process');
const notifier = require('../notifier');

module.exports = {
  async fixCode(errorMsg, filePath) {
    console.log('\n[ai-fixer] 🏛️ Звертаємось до CYBRA Parliament (IT Department)...');
    try {
      const taskText = `[AI-FIX REQUEST] Помилка в ${String(filePath)}: ${String(errorMsg)}`;
      console.log('[ai-fixer] 📤 Відправка задачі в Redis-чергу Парламенту...');

      // Pass arguments directly: never interpolate untrusted text into a shell command.
      execFileSync('cybra-it', ['task', taskText], {
        cwd: path.resolve(__dirname, '../../'),
        stdio: 'pipe',
        encoding: 'utf8'
      });

      console.log('[ai-fixer] ✅ Задача створена. Парламент аналізує...');
      await notifier.send(
        'Parliament Task Created',
        `AI-Fix задача для ${String(filePath)} відправлена в IT-Департамент.`,
        'info'
      );
    } catch (e) {
      console.error(`[ai-fixer] ❌ Не вдалося створити задачу в Парламенті: ${e.message}`);
    }
    return false;
  }
};
