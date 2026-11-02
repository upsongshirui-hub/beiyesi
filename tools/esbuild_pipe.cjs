/* Windows build-only adapter for esbuild's large transform inputs.
 * esbuild uses a temporary file for >1 MiB inputs. If writing that file is
 * unavailable, its JS API already falls back to the normal service pipe.
 * Select that fallback on Windows to avoid denied deletion of encrypted or
 * protected temp files. Do not modify installed dependencies or other writes.
 */
if (process.platform === 'win32') {
  const fs = require('node:fs');
  const path = require('node:path');
  const os = require('node:os');
  const original = fs.writeFile;
  const tempRoot = path.resolve(os.tmpdir()).toLowerCase();
  fs.writeFile = function (file, data, ...args) {
    const callback = args.at(-1);
    if (typeof file === 'string' && typeof callback === 'function'
      && /^esbuild-[a-f0-9]{64}$/i.test(path.basename(file))
      && path.resolve(path.dirname(file)).toLowerCase() === tempRoot) {
      const error = Object.assign(new Error('Use the esbuild service pipe for transform input'),
        {code: 'ENOSYS'});
      queueMicrotask(() => callback(error));
      return;
    }
    return original.call(this, file, data, ...args);
  };
}
