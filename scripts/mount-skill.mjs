#!/usr/bin/env node
/**
 * mount-skill.mjs — 将 agent-env-bootstrap 挂载到通用技能目录 ~/.agents/skills/
 * 零依赖；Windows 默认使用免管理员权限的目录 Junction。
 *
 * 用法：
 *   node scripts/mount-skill.mjs install [--target <dir>] [--copy] [--sync-workbuddy] [--replace]
 */

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..');
const SKILL_NAME = 'agent-env-bootstrap';
const SRC_DIR = path.join(REPO_ROOT, 'skills', SKILL_NAME);
const HOME = os.homedir();
const IS_WIN = process.platform === 'win32';

function parseArgs(argv) {
  const o = { _: [] };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a.startsWith('--')) {
      const k = a.slice(2);
      o[k] = (argv[i + 1] && !argv[i + 1].startsWith('--')) ? argv[++i] : true;
    } else o._.push(a);
  }
  return o;
}

function copyDir(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const e of fs.readdirSync(src, { withFileTypes: true })) {
    const s = path.join(src, e.name);
    const d = path.join(dst, e.name);
    if (e.isDirectory()) copyDir(s, d);
    else fs.copyFileSync(s, d);
  }
}

function sameTarget(a, b) {
  try {
    return fs.realpathSync(a).toLowerCase() === fs.realpathSync(b).toLowerCase();
  } catch (_) {
    return path.resolve(a).toLowerCase() === path.resolve(b).toLowerCase();
  }
}

function mountOne(targetRoot, opts) {
  fs.mkdirSync(targetRoot, { recursive: true });
  const dst = path.join(targetRoot, SKILL_NAME);
  let st = null;
  try { st = fs.lstatSync(dst); } catch (_) {}

  if (st) {
    if (st.isSymbolicLink() && sameTarget(SRC_DIR, dst)) {
      console.log(`  [OK]   ${SKILL_NAME} 已挂载 -> ${dst.replace(/\\/g, '/')}`);
      return;
    }
    if (!opts.replace) {
      console.log(`  [SKIP] 目标已存在: ${dst.replace(/\\/g, '/')}（如需备份替换请传 --replace）`);
      return;
    }
    if (st.isSymbolicLink()) fs.unlinkSync(dst);
    else {
      const bak = `${dst}.bak-${Date.now()}`;
      fs.renameSync(dst, bak);
      console.log(`  [BAK]  已备份原目录至 ${bak.replace(/\\/g, '/')}`);
    }
  }

  if (opts.copy) {
    copyDir(SRC_DIR, dst);
    console.log(`  [COPY] 已复制 ${SKILL_NAME} -> ${dst.replace(/\\/g, '/')}`);
  } else {
    try {
      fs.symlinkSync(SRC_DIR, dst, IS_WIN ? 'junction' : 'dir');
      console.log(`  [LINK] 已通过 ${IS_WIN ? 'Junction' : 'Symlink'} 挂载 ${SKILL_NAME} -> ${dst.replace(/\\/g, '/')}`);
    } catch (e) {
      copyDir(SRC_DIR, dst);
      console.log(`  [COPY] 链接受限 (${e.code || e.message})，已自动降级复制 -> ${dst.replace(/\\/g, '/')}`);
    }
  }
}

const argv = parseArgs(process.argv.slice(2));
const primary = argv.target ? path.resolve(String(argv.target)) : path.join(HOME, '.agents', 'skills');
mountOne(primary, { copy: !!argv.copy, replace: !!argv.replace });
if (argv['sync-workbuddy']) {
  mountOne(path.join(HOME, '.workbuddy-ai', 'skills'), { copy: !!argv.copy, replace: !!argv.replace });
}
