/**
 * Enforces one source of truth for colour. Fails if
 *   - a colour value is written anywhere but src/theme/colors.js, or
 *   - a file outside src/theme/ imports that module directly.
 *
 * Run with: npm run check:colors
 */
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const SOURCE = 'src/theme/colors.js';

const RULES = [
  { name: 'hex colour', pattern: /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b/ },
  { name: 'rgb() / hsl() colour', pattern: /\b(?:rgba?|hsla?)\(\s*[\d.]/ },
  {
    name: 'named CSS colour',
    pattern: /(?:color|background|fill|stroke)\w*\s*[:=]\s*\{?\s*['"`](?:white|black|red|green|blue|yellow|orange|purple|pink|gr[ae]y)['"`]/i,
  },
];
const DIRECT_IMPORT = /from\s+['"][^'"]*(?:theme\/colors|\.\/colors)['"]/;

const walk = (dir) =>
  readdirSync(dir, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory() ? walk(join(dir, entry.name)) : [join(dir, entry.name)]);

const files = [...walk(join(root, 'src')).filter((f) => /\.(jsx?|tsx?|css)$/.test(f)), join(root, 'index.html')];
const problems = [];

for (const file of files) {
  const name = relative(root, file).replaceAll('\\', '/');
  if (name === SOURCE) continue;
  readFileSync(file, 'utf8').split('\n').forEach((text, i) => {
    for (const rule of RULES) {
      if (rule.pattern.test(text)) problems.push(`${name}:${i + 1}  ${rule.name}: ${text.trim()}`);
    }
    if (!name.startsWith('src/theme/') && DIRECT_IMPORT.test(text)) {
      problems.push(`${name}:${i + 1}  import colours through the theme, not ${SOURCE}`);
    }
  });
}

if (problems.length) {
  console.error(`Colours belong in ${SOURCE}:\n\n${problems.join('\n')}`);
  process.exit(1);
}
console.log(`OK: ${files.length} files checked; colour values appear only in ${SOURCE}.`);
