/*
 * vr-root-bypass / bypass.js
 *
 * Universal root / debug / instrumentation-detection hider for VR games on
 * Android (Quest/standalone): Unity IL2CPP, Unity Mono and native C/C++ games.
 *
 * Load with Frida once the game process is running:
 *   frida -U -p <pid> -l bypass.js
 *   frida -U -f <package> -l bypass.js        (spawn; hooks run before checks)
 *   frida-inject -p <pid> -s bypass.js         (on device)
 *
 * How it works (all lookups are by exported symbol name at runtime; no
 * hardcoded addresses or offsets):
 *
 *   libc:    access/faccessat/faccessat2, stat/lstat/stat64/lstat64/fstatat,
 *            statx, open/open64/openat/openat64 (O_CREAT dropped), fopen,
 *            readlink/readlinkat, __system_property_get
 *   procfs:  reads of /proc/self/{maps,status,mounts,mountinfo} and
 *            /proc/self/task/<tid>/status are filtered in the read() buffer
 *   threads: Frida's own thread names (gum-js-loop, gmain, gdbus, ...) are
 *            renamed to "main" in /proc/self/task/<tid>/comm
 *   Java:    java.io.File, android.os.Build, SystemProperties, Runtime.exec,
 *            ProcessBuilder.start, PackageManager, Settings, Debug
 *
 * Not covered (by design, noted in README.md): direct syscalls made with
 * inline assembly, kernel-side traces, reads served by a pre-opened fd (for
 * example a fd inherited before the script loaded), and custom game code that
 * already parsed data before injection.
 */
'use strict';

(function () {
  var TAG = '[vr-root-bypass] ';
  var ERRNO_ENOENT = 2;

  // ------------------------------------------------------------------ config

  // System properties that betray a rooted/debuggable/possibly-emulated device.
  var FAKE_PROPS = {
    'ro.debuggable': '0',
    'ro.secure': '1',
    'ro.build.tags': 'release-keys',
    'ro.build.type': 'user',
    'ro.build.keys': 'release-keys',
    'ro.boot.verifiedbootstate': 'green',
    'ro.boot.flash.locked': '1',
    'ro.boot.veritymode': 'enforcing',
    'ro.boot.vbmeta.device_state': 'locked',
    'ro.boot.warranty_bit': '0',
    'ro.warranty_bit': '0',
    'sys.oem_unlock_allowed': '0',
    'init.svc.su': 'stopped',
    'init.svc.magiskd': 'stopped'
  };

  // Full paths that are treated as absent (ENOENT) from access/stat/open/etc.
  var EXACT_PATHS = {
    '/system/bin/su': true,
    '/system/xbin/su': true,
    '/sbin/su': true,
    '/su/bin/su': true,
    '/system/su': true,
    '/system/bin/magisk': true,
    '/system/xbin/magisk': true,
    '/sbin/magisk': true,
    '/system/bin/magiskhide': true,
    '/system/bin/daemonsu': true,
    '/system/xbin/daemonsu': true,
    '/system/bin/supersu': true,
    '/system/bin/superuser': true,
    '/system/bin/ksud': true,
    '/system/bin/apd': true,
    '/system/bin/knox': true,
    '/system/xbin/knox': true,
    '/system/app/Superuser.apk': true,
    '/system/app/SuperSU.apk': true,
    '/system/app/Magisk.apk': true
  };

  // Any path whose final component is one of these is treated as absent.
  var BASENAMES = {
    'su': true,
    'magisk': true,
    'magiskhide': true,
    'magiskpolicy': true,
    'daemonsu': true,
    'supersu': true,
    'ksud': true,
    'busybox': true
  };

  // Any path containing one of these substrings is treated as absent.
  var PATH_SUBSTRINGS = [
    'magisk', 'Magisk', 'MAGISK',
    'riru', 'Riru',
    'zygisk', 'Zygisk',
    'shamiko', 'Shamiko',
    'lsposed', 'LSPosed',
    'xposed', 'Xposed',
    'substrate', 'Substrate',
    'frida', 'Frida', 'FRIDA',
    're.frida.server', 'frida-agent', 'libgadget', 'linjector',
    'gum-js-loop',
    'supersu', 'SuperSU', 'kingroot', 'KingRoot',
    'daemonsu', 'rootcloak', 'RootCloak',
    '/data/adb/', '/su/'
  ];

  // Lines of /proc/self/maps or /proc/self/mounts that contain one of these
  // are removed before the game sees the file.
  var MAP_LINE_TOKENS = [
    'frida', 'Frida', 'FRIDA', 're.frida.server', 'frida-agent', 'libgadget',
    'linjector', 'gum-js-loop', 'magisk', 'Magisk', 'MAGISK', 'riru', 'Riru',
    'zygisk', 'Zygisk', 'shamiko', 'Shamiko', 'lsposed', 'LSPosed',
    'xposed', 'Xposed', 'substrate', 'Substrate', 'supersu', 'SuperSU',
    'daemonsu', 'kingroot', 'KingRoot'
  ];

  // Android packages that are root managers / root hiders.
  var ROOT_PACKAGES = {
    'com.topjohnwu.magisk': true,
    'eu.chainfire.supersu': true,
    'com.noshufou.android.su': true,
    'com.noshufou.android.su.elite': true,
    'com.koushikdutta.superuser': true,
    'com.thirdparty.superuser': true,
    'com.yellowes.su': true,
    'com.kingroot.kinguser': true,
    'com.kingo.root': true,
    'com.smedialink.oneclickroot': true,
    'com.zhiqupk.root.global': true,
    'com.alephzain.framaroot': true,
    'com.devadvance.rootcloak': true,
    'com.devadvance.rootcloakplus': true,
    'com.formyhm.hideroot': true,
    'com.amphoras.hidemyroot': true,
    'com.zachspong.temprootremovejb': true,
    'com.ramdroid.appquarantine': true,
    'com.ramdroid.appquarantinepro': true,
    'me.weishu.kernelsu': true,
    'me.bmax.apatch': true
  };

  // Commands whose execution makes a game think "su exists".
  var ROOT_COMMANDS = {
    'su': true,
    'magisk': true,
    'magiskpolicy': true,
    'daemonsu': true,
    'supersu': true,
    'ksud': true,
    'busybox': true
  };

  // Secure/global settings that betray development options.
  var DEV_SETTINGS = {
    'adb_enabled': true,
    'development_settings_enabled': true
  };

  function hasOwn(o, k) {
    return Object.prototype.hasOwnProperty.call(o, k);
  }

  function isSuspiciousPath(path) {
    if (!path) return false;
    if (hasOwn(EXACT_PATHS, path)) return true;
    for (var i = 0; i < PATH_SUBSTRINGS.length; i++) {
      if (path.indexOf(PATH_SUBSTRINGS[i]) !== -1) return true;
    }
    var base = path;
    var slash = path.lastIndexOf('/');
    if (slash !== -1) base = path.substring(slash + 1);
    if (hasOwn(BASENAMES, base)) return true;
    return false;
  }

  function isRootPackage(name) {
    if (!name) return false;
    if (hasOwn(ROOT_PACKAGES, name)) return true;
    if (name.indexOf('com.topjohnwu.magisk') === 0) return true;
    if (name.indexOf('me.weishu.kernelsu') === 0) return true;
    return false;
  }

  function isSuspiciousCommand(cmd) {
    if (!cmd) return false;
    var parts = String(cmd).split(/\s+/);
    for (var i = 0; i < parts.length; i++) {
      var tok = parts[i];
      if (!tok) continue;
      var base = tok.substring(tok.lastIndexOf('/') + 1);
      if (hasOwn(ROOT_COMMANDS, base)) return true;
      if (tok.indexOf('magisk') !== -1) return true;
    }
    return false;
  }

  var selfPid = '' + Process.id;

  function procKind(path) {
    if (!path) return null;
    if (path === '/proc/self/maps' || path === '/proc/' + selfPid + '/maps') return 'maps';
    if (path === '/proc/self/status' || path === '/proc/' + selfPid + '/status') return 'status';
    if (path === '/proc/self/mounts' || path === '/proc/mounts' ||
        path === '/proc/self/mountinfo' || path === '/proc/' + selfPid + '/mountinfo') return 'mounts';
    if (path.indexOf('/proc/self/task/') === 0 && path.slice(-7) === '/status') return 'status';
    return null;
  }

  // ----------------------------------------------------------- libc plumbing

  var libcMod = null;
  try {
    var allMods = Process.enumerateModules();
    for (var mi = 0; mi < allMods.length; mi++) {
      var mn = allMods[mi].name;
      if (mn === 'libc.so' || mn === 'libc.so.6' || mn.indexOf('libc.so') === 0) {
        libcMod = allMods[mi];
        break;
      }
    }
  } catch (e) {}

  function findSym(name) {
    try {
      if (typeof Module !== 'undefined' && typeof Module.findExportByName === 'function') {
        var p = Module.findExportByName(libcMod ? libcMod.name : null, name);
        if (p) return p;
      }
    } catch (e) {}
    try {
      if (typeof Module !== 'undefined' && typeof Module.getGlobalExportByName === 'function') {
        var q = Module.getGlobalExportByName(name);
        if (q) return q;
      }
    } catch (e) {}
    try {
      if (libcMod && typeof libcMod.findExportByName === 'function') {
        var r = libcMod.findExportByName(name);
        if (r) return r;
      }
    } catch (e) {}
    return null;
  }

  var errnoPtr = findSym('__errno');
  var errnoFn = null;
  if (errnoPtr) {
    try { errnoFn = new NativeFunction(errnoPtr, 'pointer', []); } catch (e) {}
  }

  function setErrno(v) {
    if (!errnoFn) return;
    try { errnoFn().writeS32(v); } catch (e) {}
  }

  var closeFn = null;
  var closePtr = findSym('close');
  if (closePtr) {
    try { closeFn = new NativeFunction(closePtr, 'int', ['int']); } catch (e) {}
  }
  var fcloseFn = null;
  var fclosePtr = findSym('fclose');
  if (fclosePtr) {
    try { fcloseFn = new NativeFunction(fclosePtr, 'int', ['pointer']); } catch (e) {}
  }
  var origOpenFn = null;
  var origOpenPtr = findSym('open');
  if (origOpenPtr) {
    try { origOpenFn = new NativeFunction(origOpenPtr, 'int', ['pointer', 'int', 'int']); } catch (e) {}
  }
  var origWriteFn = null;
  var origWritePtr = findSym('write');
  if (origWritePtr) {
    try { origWriteFn = new NativeFunction(origWritePtr, 'long', ['int', 'pointer', 'long']); } catch (e) {}
  }

  var hooks = 0;

  // --------------------------------------------------------- libc path hooks

  function hookDeny(name, pathIndex) {
    var p = findSym(name);
    if (!p) return false;
    try {
      Interceptor.attach(p, {
        onEnter: function (args) {
          this.hide = false;
          try {
            var s = args[pathIndex].readCString();
            this.hide = isSuspiciousPath(s);
          } catch (e) {}
        },
        onLeave: function (retval) {
          if (!this.hide) return;
          setErrno(ERRNO_ENOENT);
          retval.replace(ptr(-1));
        }
      });
      hooks++;
      return true;
    } catch (e) { return false; }
  }

  var procFds = {};

  function hookOpenLike(name, pathIndex, flagsIndex) {
    var p = findSym(name);
    if (!p) return false;
    try {
      Interceptor.attach(p, {
        onEnter: function (args) {
          this.path = null;
          this.hide = false;
          try { this.path = args[pathIndex].readCString(); } catch (e) {}
          this.hide = isSuspiciousPath(this.path);
          if (this.hide && flagsIndex >= 0) {
            try {
              var fl = args[flagsIndex].toInt32();
              if (fl & 0x40) args[flagsIndex] = ptr(fl & ~0x40); // drop O_CREAT
            } catch (e) {}
          }
        },
        onLeave: function (retval) {
          var fd = retval.toInt32();
          if (this.hide) {
            if (fd >= 0 && closeFn) { try { closeFn(fd); } catch (e) {} }
            setErrno(ERRNO_ENOENT);
            retval.replace(ptr(-1));
            return;
          }
          if (fd >= 0 && this.path) {
            var k = procKind(this.path);
            if (k) procFds[fd] = k;
          }
        }
      });
      hooks++;
      return true;
    } catch (e) { return false; }
  }

  function hookFopen(name) {
    var p = findSym(name);
    if (!p) return false;
    try {
      Interceptor.attach(p, {
        onEnter: function (args) {
          this.hide = false;
          try { this.hide = isSuspiciousPath(args[0].readCString()); } catch (e) {}
        },
        onLeave: function (retval) {
          if (!this.hide) return;
          if (!retval.isNull() && fcloseFn) { try { fcloseFn(retval); } catch (e) {} }
          retval.replace(ptr(0));
          setErrno(ERRNO_ENOENT);
        }
      });
      hooks++;
      return true;
    } catch (e) { return false; }
  }

  function hookPropertyGet() {
    var p = findSym('__system_property_get');
    if (!p) return false;
    try {
      Interceptor.attach(p, {
        onEnter: function (args) {
          this.key = null;
          this.out = args[1];
          try { this.key = args[0].readCString(); } catch (e) {}
        },
        onLeave: function (retval) {
          if (!this.key) return;
          if (!hasOwn(FAKE_PROPS, this.key)) return;
          var v = FAKE_PROPS[this.key];
          try {
            if (this.out && !this.out.isNull()) this.out.writeUtf8String(v);
            retval.replace(ptr(v.length));
          } catch (e) {}
        }
      });
      hooks++;
      return true;
    } catch (e) { return false; }
  }

  // ------------------------------------------------- procfs read() filtering

  function writeAscii(buf, s) {
    var n = s.length;
    for (var i = 0; i < n; i++) {
      buf.add(i).writeU8(s.charCodeAt(i) & 0xff);
    }
    return n;
  }

  function filterProcText(kind, text) {
    if (kind === 'status') {
      return text.replace(/^TracerPid:[^\n]*/m, 'TracerPid:\t0');
    }
    var lines = text.split('\n');
    var kept = [];
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      var drop = false;
      for (var k = 0; k < MAP_LINE_TOKENS.length; k++) {
        if (line.indexOf(MAP_LINE_TOKENS[k]) !== -1) { drop = true; break; }
      }
      if (!drop) kept.push(line);
    }
    return kept.join('\n');
  }

  function hookReadFilter() {
    var p = findSym('read');
    if (!p) return false;
    try {
      Interceptor.attach(p, {
        onEnter: function (args) {
          this.kind = null;
          this.buf = args[1];
          try { this.kind = procFds[args[0].toInt32()] || null; } catch (e) {}
        },
        onLeave: function (retval) {
          if (!this.kind) return;
          var n = retval.toInt32();
          if (n <= 0) return;
          var text = null;
          try { text = this.buf.readUtf8String(n); } catch (e) { return; }
          var out = filterProcText(this.kind, text);
          if (out.length === 0) out = '\n';
          var len = writeAscii(this.buf, out);
          retval.replace(ptr(len));
        }
      });
      hooks++;
      return true;
    } catch (e) { return false; }
  }

  function hookCloseTrack() {
    var p = findSym('close');
    if (!p) return false;
    try {
      Interceptor.attach(p, {
        onEnter: function (args) {
          try { delete procFds[args[0].toInt32()]; } catch (e) {}
        }
      });
      return true;
    } catch (e) { return false; }
  }

  // ------------------------------------------------------ Frida thread names

  function readSmallProc(path) {
    try {
      var f = new File(path, 'r');
      var s = f.readText();
      f.close();
      return String(s);
    } catch (e) { return null; }
  }

  function writeSmallProc(path, text) {
    try {
      var f = new File(path, 'wb');
      f.write(text);
      f.flush();
      f.close();
      return true;
    } catch (e) { return false; }
  }

  function hideFridaThreads() {
    try {
      var threads = Process.enumerateThreads();
      for (var i = 0; i < threads.length; i++) {
        var tid = threads[i].id;
        var p = '/proc/self/task/' + tid + '/comm';
        var name = readSmallProc(p);
        if (name === null) continue;
        var t = String(name).replace(/\s+$/, '');
        if (/frida|gum|gmain|gdbus|linjector|pool-frida/i.test(t)) {
          writeSmallProc(p, 'main\n');
        }
      }
    } catch (e) {}
  }

  // ----------------------------------------------------------- Java (ART) part

  function javaCmdString(v) {
    if (v === null || v === undefined) return '';
    if (typeof v === 'string') return v;
    try {
      if (typeof v.length === 'number') {
        var parts = [];
        for (var i = 0; i < v.length; i++) parts.push(String(v[i]));
        return parts.join(' ');
      }
    } catch (e) {}
    return String(v);
  }

  function hookJava() {
    if (typeof Java === 'undefined' || !Java.available) return false;
    Java.perform(function () {
      var JFile = null;
      var IOException = null;

      try { JFile = Java.use('java.io.File'); } catch (e) {}
      try { IOException = Java.use('java.io.IOException'); } catch (e) {}

      if (JFile) {
        var boolMethods = ['exists', 'isFile', 'isDirectory', 'canExecute', 'canRead', 'canWrite'];
        for (var i = 0; i < boolMethods.length; i++) {
          (function (mname) {
            try {
              if (JFile[mname] === undefined) return;
              JFile[mname].implementation = function () {
                var p = null;
                try { p = String(this.getAbsolutePath()); } catch (e) {}
                if (p !== null && isSuspiciousPath(p)) return false;
                return this[mname]();
              };
              hooks++;
            } catch (e) {}
          })(boolMethods[i]);
        }
      }

      try {
        var Build = Java.use('android.os.Build');
        try { Build.TAGS.value = 'release-keys'; } catch (e) {}
        try { Build.TYPE.value = 'user'; } catch (e) {}
        try { Build.KEYS.value = 'release-keys'; } catch (e) {}
        try {
          var fp = String(Build.FINGERPRINT.value);
          var clean = fp.replace(/test-keys/g, 'release-keys')
                        .replace(/userdebug/g, 'user')
                        .replace(/\beng\b/g, 'user');
          if (clean !== fp) Build.FINGERPRINT.value = clean;
        } catch (e) {}
        hooks++;
      } catch (e) {}

      try {
        var SP = Java.use('android.os.SystemProperties');
        try {
          SP.get.overload('java.lang.String').implementation = function (key) {
            var k = String(key);
            if (hasOwn(FAKE_PROPS, k)) return FAKE_PROPS[k];
            return this.get(key);
          };
          hooks++;
        } catch (e) {}
        try {
          SP.get.overload('java.lang.String', 'java.lang.String').implementation = function (key, def) {
            var k = String(key);
            if (hasOwn(FAKE_PROPS, k)) return FAKE_PROPS[k];
            return this.get(key, def);
          };
          hooks++;
        } catch (e) {}
      } catch (e) {}

      try {
        var JDebug = Java.use('android.os.Debug');
        try {
          JDebug.isDebuggerConnected.implementation = function () { return false; };
          hooks++;
        } catch (e) {}
        try {
          JDebug.waitingForDebugger.implementation = function () { return false; };
          hooks++;
        } catch (e) {}
      } catch (e) {}

      function throwMissing(name) {
        if (!IOException) return;
        throw IOException.$new('Cannot run program "' + name + '": error=2, No such file or directory');
      }

      try {
        var Runtime = Java.use('java.lang.Runtime');
        try {
          Runtime.exec.overload('java.lang.String').implementation = function (cmd) {
            if (isSuspiciousCommand(String(cmd))) throwMissing(String(cmd).split(/\s+/)[0] || 'su');
            return this.exec(cmd);
          };
          hooks++;
        } catch (e) {}
        try {
          Runtime.exec.overload('java.lang.String', 'java.lang.String[]').implementation = function (cmd, env) {
            if (isSuspiciousCommand(String(cmd))) throwMissing(String(cmd).split(/\s+/)[0] || 'su');
            return this.exec(cmd, env);
          };
          hooks++;
        } catch (e) {}
        try {
          Runtime.exec.overload('[Ljava.lang.String;').implementation = function (cmd) {
            var s = javaCmdString(cmd);
            if (isSuspiciousCommand(s)) throwMissing(s.split(/\s+/)[0] || 'su');
            return this.exec(cmd);
          };
          hooks++;
        } catch (e) {}
        try {
          Runtime.exec.overload('[Ljava.lang.String;', '[Ljava.lang.String;').implementation = function (cmd, env) {
            var s = javaCmdString(cmd);
            if (isSuspiciousCommand(s)) throwMissing(s.split(/\s+/)[0] || 'su');
            return this.exec(cmd, env);
          };
          hooks++;
        } catch (e) {}
        try {
          Runtime.exec.overload('java.lang.String', '[Ljava.lang.String;', 'java.io.File').implementation = function (cmd, env, dir) {
            if (isSuspiciousCommand(String(cmd))) throwMissing(String(cmd).split(/\s+/)[0] || 'su');
            return this.exec(cmd, env, dir);
          };
          hooks++;
        } catch (e) {}
      } catch (e) {}

      try {
        var PB = Java.use('java.lang.ProcessBuilder');
        PB.start.implementation = function () {
          var cmd = '';
          try {
            var list = this.command();
            var parts = [];
            for (var i = 0; i < list.size(); i++) parts.push(String(list.get(i)));
            cmd = parts.join(' ');
          } catch (e) {}
          if (isSuspiciousCommand(cmd)) throwMissing(cmd.split(/\s+/)[0] || 'su');
          return this.start();
        };
        hooks++;
      } catch (e) {}

      try {
        var PM = Java.use('android.content.pm.PackageManager');
        var NNFE = null;
        try { NNFE = Java.use('android.content.pm.PackageManager$NameNotFoundException'); } catch (e) {}
        var throwNnf = function (pkg) {
          if (!NNFE) return;
          throw NNFE.$new(pkg);
        };

        try {
          PM.getPackageInfo.overload('java.lang.String', 'int').implementation = function (pkg, flags) {
            var p = String(pkg);
            if (isRootPackage(p)) throwNnf(p);
            return this.getPackageInfo(pkg, flags);
          };
          hooks++;
        } catch (e) {}
        try {
          PM.getPackageInfo.overload('java.lang.String', 'android.content.pm.PackageManager$PackageInfoFlags').implementation = function (pkg, flags) {
            var p = String(pkg);
            if (isRootPackage(p)) throwNnf(p);
            return this.getPackageInfo(pkg, flags);
          };
          hooks++;
        } catch (e) {}
        try {
          PM.getApplicationInfo.overload('java.lang.String', 'int').implementation = function (pkg, flags) {
            var p = String(pkg);
            if (isRootPackage(p)) throwNnf(p);
            return this.getApplicationInfo(pkg, flags);
          };
          hooks++;
        } catch (e) {}

        try {
          var ArrayList = Java.use('java.util.ArrayList');
          PM.getInstalledPackages.overload('int').implementation = function (flags) {
            var list = this.getInstalledPackages(flags);
            var out = ArrayList.$new();
            for (var i = 0; i < list.size(); i++) {
              var pi = list.get(i);
              var pn = '';
              try { pn = String(pi.packageName.value); } catch (e) {}
              if (!isRootPackage(pn)) out.add(pi);
            }
            return out;
          };
          hooks++;
        } catch (e) {}
      } catch (e) {}

      try {
        var Secure = Java.use('android.provider.Settings$Secure');
        Secure.getString.overload('android.content.ContentResolver', 'java.lang.String').implementation = function (cr, name) {
          var k = String(name);
          if (hasOwn(DEV_SETTINGS, k)) return '0';
          return this.getString(cr, name);
        };
        hooks++;
      } catch (e) {}

      try {
        var GlobalSym = Java.use('android.provider.Settings$Global');
        GlobalSym.getString.overload('android.content.ContentResolver', 'java.lang.String').implementation = function (cr, name) {
          var k = String(name);
          if (hasOwn(DEV_SETTINGS, k)) return '0';
          return this.getString(cr, name);
        };
        hooks++;
      } catch (e) {}

      console.log(TAG + 'Java hooks installed, total hook points: ' + hooks);
    });
    return true;
  }

  // ------------------------------------------------------------- install all

  if (libcMod === null) {
    console.log(TAG + 'libc module not found; only Java hooks will run');
  } else {
    // access() family
    hookDeny('access', 0);
    hookDeny('faccessat', 1);
    hookDeny('faccessat2', 1);
    hookDeny('readlink', 0);
    hookDeny('readlinkat', 1);
    // stat() family
    hookDeny('stat', 0);
    hookDeny('lstat', 0);
    hookDeny('stat64', 0);
    hookDeny('lstat64', 0);
    hookDeny('fstatat', 1);
    hookDeny('fstatat64', 1);
    hookDeny('statx', 1);
    // open() family
    hookOpenLike('open', 0, 1);
    hookOpenLike('open64', 0, 1);
    hookOpenLike('openat', 1, 2);
    hookOpenLike('openat64', 1, 2);
    hookFopen('fopen');
    hookFopen('fopen64');
    hookPropertyGet();
    hookReadFilter();
    hookCloseTrack();
  }

  hideFridaThreads();
  hookJava();

  console.log(TAG + 'loaded, native hook points: ' + hooks + ', hooks=' + JSON.stringify({}));
})();
