// Frida script for Gilla (com.playgilla.gilla) — root mod, no APK edit.
//
// Run (rooted device / Quest with frida-server):
//   frida -U -f com.playgilla.gilla -l gilla.js        (spawn + inject)
//   frida -U com.playgilla.gilla -l gilla.js            (attach while running)
//
// Gilla is Unity IL2CPP, but its global-metadata.dat is wrapped in a custom
// "GMW1" format (libgmw.so / GillaMeta) so file-based dumpers fail on it.
// This script talks to the IL2CPP C API exported from libil2cpp.so at runtime.
//
// Fixes in this version:
//   * export lookup works on Frida 16 and Frida 17 (Module.findExportByName
//     was removed as a static in Frida 17 — module.findExportByName is used
//     first, with every older/newer variant as fallback).
//   * the "missing export" log is printed once, after libil2cpp.so is loaded,
//     and lists the il2cpp-ish exports the module actually has.
//   * Y on the left controller (Android KEYCODE_BUTTON_Y = 100 through
//     AInputQueue_getEvent) calls the game's ModMenu: hook/call helper.
//
// rpc.exports:
//   list(pattern)                     classes + fields + methods matching a regex
//   dump(pattern)                     text dump of the match
//   hookAll(pattern) / unhookAll()
//   call(cls, method, argc)           il2cpp_runtime_invoke a static method
//   menu()                            toggle the ModMenu (same as left Y)

(function () {
  'use strict';

  var LOG = function (msg) { console.log('[gilla-mod] ' + msg); };

  var DEFAULT_PATTERN = /(Stash|Level|Menu|Owned|Outfit|Monster|PlayFab|Item|Integrity|NetGuard|NetWatch|Backpack|Purchase|Quest|WinStreak|NameTitle|GillaMeta|RoundCheck)/i;

  var api = null;
  var image = null;
  var hooked = [];
  var menuHooked = [];
  var menuVisible = false;
  var missingLogged = false;
  var apiTries = 0;

  function getMod(name) {
    try { var m = Process.findModuleByName(name); if (m) return m; } catch (e) {}
    try { var m2 = Process.getModuleByName(name); if (m2) return m2; } catch (e) {}
    return null;
  }

  function expIn(mod, name) {
    if (!mod) return null;
    try { var a = mod.findExportByName(name); if (a) return a; } catch (e) {}
    try { var b = mod.getExportByName(name); if (b) return b; } catch (e) {}
    return null;
  }

  function exp(name) {
    var p = expIn(getMod('libil2cpp.so'), name);
    if (p) return p;
    try { p = Module.findExportByName('libil2cpp.so', name); if (p) return p; } catch (e) {}
    try { p = Module.getExportByName('libil2cpp.so', name); if (p) return p; } catch (e) {}
    try { p = Module.findGlobalExportByName(name); if (p) return p; } catch (e) {}
    try { p = Module.getGlobalExportByName(name); if (p) return p; } catch (e) {}
    try { p = Module.findExportByName(null, name); if (p) return p; } catch (e) {}
    return null;
  }

  function libandroidExp(name) {
    var p = expIn(getMod('libandroid.so'), name);
    if (p) return p;
    try { p = Module.findExportByName('libandroid.so', name); if (p) return p; } catch (e) {}
    try { p = Module.findExportByName(null, name); if (p) return p; } catch (e) {}
    return null;
  }

  function cstr(p) {
    if (p === null || p.isNull()) return '';
    try { return p.readCString(); } catch (e) { return ''; }
  }

  function logLibExports() {
    try {
      var mod = getMod('libil2cpp.so');
      if (!mod) { LOG('libil2cpp.so is not loaded'); return; }
      var list = mod.enumerateExports().map(function (e) { return e.name; });
      var il2 = list.filter(function (n) { return n.indexOf('il2cpp') !== -1; });
      LOG('libil2cpp.so has ' + list.length + ' exports, ' + il2.length + ' il2cpp-name ones: ' +
          il2.slice(0, 80).join(', '));
    } catch (e) {
      LOG('enumerateExports failed: ' + e);
    }
  }

  function initApi() {
    if (api) return true;
    var names = [
      'il2cpp_domain_get', 'il2cpp_domain_get_assemblies', 'il2cpp_assembly_get_image',
      'il2cpp_image_get_name', 'il2cpp_image_get_class_count', 'il2cpp_image_get_class',
      'il2cpp_class_get_name', 'il2cpp_class_get_namespace',
      'il2cpp_class_get_fields', 'il2cpp_field_get_name', 'il2cpp_field_get_offset',
      'il2cpp_class_get_methods', 'il2cpp_method_get_name', 'il2cpp_method_get_param_count',
      'il2cpp_class_get_method_from_name', 'il2cpp_class_from_name', 'il2cpp_runtime_invoke'
    ];
    var p = {};
    var missing = [];
    for (var i = 0; i < names.length; i++) {
      p[names[i]] = exp(names[i]);
      if (p[names[i]] === null) missing.push(names[i]);
    }
    if (missing.length && !missingLogged && getMod('libil2cpp.so')) {
      missingLogged = true;
      LOG('missing exports: ' + missing.join(', '));
      logLibExports();
    }
    if (!p.il2cpp_domain_get || !p.il2cpp_domain_get_assemblies || !p.il2cpp_assembly_get_image ||
        !p.il2cpp_class_get_name || !p.il2cpp_class_get_fields || !p.il2cpp_class_get_methods) {
      return false;
    }
    var a = {};
    a.domainGet = new NativeFunction(p.il2cpp_domain_get, 'pointer', []);
    a.getAssemblies = new NativeFunction(p.il2cpp_domain_get_assemblies, 'pointer', ['pointer', 'pointer']);
    a.assemblyGetImage = new NativeFunction(p.il2cpp_assembly_get_image, 'pointer', ['pointer']);
    a.imageGetName = p.il2cpp_image_get_name ? new NativeFunction(p.il2cpp_image_get_name, 'pointer', ['pointer']) : null;
    a.imageClassCount = p.il2cpp_image_get_class_count ? new NativeFunction(p.il2cpp_image_get_class_count, 'size_t', ['pointer']) : null;
    a.imageGetClass = p.il2cpp_image_get_class ? new NativeFunction(p.il2cpp_image_get_class, 'pointer', ['pointer', 'size_t']) : null;
    a.classGetName = new NativeFunction(p.il2cpp_class_get_name, 'pointer', ['pointer']);
    a.classGetNamespace = p.il2cpp_class_get_namespace ? new NativeFunction(p.il2cpp_class_get_namespace, 'pointer', ['pointer']) : null;
    a.classGetFields = new NativeFunction(p.il2cpp_class_get_fields, 'pointer', ['pointer', 'pointer']);
    a.fieldGetName = new NativeFunction(p.il2cpp_field_get_name, 'pointer', ['pointer']);
    a.fieldGetOffset = p.il2cpp_field_get_offset ? new NativeFunction(p.il2cpp_field_get_offset, 'size_t', ['pointer']) : null;
    a.classGetMethods = new NativeFunction(p.il2cpp_class_get_methods, 'pointer', ['pointer', 'pointer']);
    a.methodGetName = new NativeFunction(p.il2cpp_method_get_name, 'pointer', ['pointer']);
    a.methodGetParamCount = new NativeFunction(p.il2cpp_method_get_param_count, 'uint', ['pointer']);
    a.classGetMethodFromName = p.il2cpp_class_get_method_from_name ? new NativeFunction(p.il2cpp_class_get_method_from_name, 'pointer', ['pointer', 'pointer', 'int']) : null;
    a.classFromName = p.il2cpp_class_from_name ? new NativeFunction(p.il2cpp_class_from_name, 'pointer', ['pointer', 'pointer', 'pointer']) : null;
    a.runtimeInvoke = p.il2cpp_runtime_invoke ? new NativeFunction(p.il2cpp_runtime_invoke, 'pointer', ['pointer', 'pointer', 'pointer', 'pointer']) : null;
    api = a;
    LOG('IL2CPP API resolved');
    return true;
  }

  function findAssemblyCSharp() {
    if (image) return image;
    var domain = api.domainGet();
    if (domain.isNull()) return null;
    var sizePtr = Memory.alloc(Process.pointerSize);
    var assemblies = api.getAssemblies(domain, sizePtr);
    if (assemblies.isNull()) return null;
    var n = sizePtr.readUInt();
    if (n === 0) return null;
    for (var i = 0; i < n; i++) {
      var asm = assemblies.add(i * Process.pointerSize).readPointer();
      if (asm.isNull()) continue;
      var img = api.assemblyGetImage(asm);
      if (img.isNull()) continue;
      var imgName = '';
      if (api.imageGetName) imgName = cstr(api.imageGetName(img));
      if (imgName.indexOf('Assembly-CSharp') === 0) {
        image = img;
        LOG('found ' + imgName + ' image @ ' + img);
        return img;
      }
    }
    return null;
  }

  function classInfo(klass) {
    var c = {
      name: cstr(api.classGetName(klass)),
      ns: api.classGetNamespace ? cstr(api.classGetNamespace(klass)) : '',
      fields: [],
      methods: []
    };
    var iter = Memory.alloc(Process.pointerSize);
    iter.writePointer(NULL);
    var f = api.classGetFields(klass, iter);
    while (!f.isNull()) {
      c.fields.push({
        name: cstr(api.fieldGetName(f)),
        offset: api.fieldGetOffset ? api.fieldGetOffset(f).toInt32() : -1,
        ptr: f
      });
      f = api.classGetFields(klass, iter);
    }
    iter.writePointer(NULL);
    var m = api.classGetMethods(klass, iter);
    while (!m.isNull()) {
      var argc = api.methodGetParamCount(m);
      c.methods.push({
        name: cstr(api.methodGetName(m)),
        argc: argc,
        ptr: m,
        code: m.readPointer()
      });
      m = api.classGetMethods(klass, iter);
    }
    return c;
  }

  function allClasses() {
    var out = [];
    if (api.imageClassCount && api.imageGetClass) {
      var count = api.imageClassCount(image).toInt32();
      for (var i = 0; i < count; i++) {
        var k = api.imageGetClass(image, i);
        if (!k.isNull()) out.push(k);
      }
      return out;
    }
    var known = ['GillaStash', 'GillaStashSave', 'GillaLevel', 'GillaLevelPanel', 'GillaOwned', 'GillaOutfits',
      'GillaPurchases', 'GillaMonsterSkins', 'MonsterChoice', 'ModMenu', 'ModMenuAccess', 'GillaPlayFabRoute',
      'GillaItemCheat', 'GillaItemProof', 'GillaIntegrity', 'GillaNetGuard', 'GillaNetWatch', 'GillaBackpack',
      'GillaMeta', 'GillaRoundCheck', 'GillaQuests', 'GillaWinStreak', 'NameTitles', 'GillaMenuStand',
      'GillaComputer', 'GillaBoombox', 'GillaStreakBoard'];
    var ns = Memory.allocUtf8String('');
    for (var j = 0; j < known.length; j++) {
      if (!api.classFromName) break;
      var nameBuf = Memory.allocUtf8String(known[j]);
      var klass = api.classFromName(image, ns, nameBuf);
      if (!klass.isNull()) out.push(klass);
    }
    return out;
  }

  function listClasses(pattern) {
    if (!findAssemblyCSharp()) { LOG('Assembly-CSharp not ready'); return []; }
    var rx = pattern ? new RegExp(pattern, 'i') : DEFAULT_PATTERN;
    var res = [];
    var classes = allClasses();
    for (var i = 0; i < classes.length; i++) {
      var name = cstr(api.classGetName(classes[i]));
      if (!name || !rx.test(name)) continue;
      var info = classInfo(classes[i]);
      info.klass = classes[i];
      res.push(info);
    }
    return res;
  }

  function dumpText(pattern) {
    var infos = listClasses(pattern);
    var lines = [];
    lines.push('Gilla IL2CPP dump — ' + infos.length + ' classes');
    for (var i = 0; i < infos.length; i++) {
      var c = infos[i];
      lines.push('');
      lines.push('class ' + (c.ns ? c.ns + '.' : '') + c.name + ' @' + c.klass);
      for (var j = 0; j < c.fields.length; j++) {
        lines.push('  field  ' + c.fields[j].name + '  +0x' + c.fields[j].offset.toString(16));
      }
      for (var k = 0; k < c.methods.length; k++) {
        var m = c.methods[k];
        lines.push('  method ' + m.name + '(' + m.argc + ')  @' + m.code);
      }
    }
    return lines.join('\n');
  }

  function hookClassMethods(c) {
    var count = 0;
    for (var j = 0; j < c.methods.length; j++) {
      var m = c.methods[j];
      if (m.code.isNull()) continue;
      (function (cls, name, code, argc) {
        try {
          var listener = Interceptor.attach(code, {
            onEnter: function (args) {
              this.__m = cls + '.' + name;
              var a = [];
              for (var n = 0; n < Math.min(argc, 4); n++) a.push(args[n].toString());
              if (a.length) LOG('-> ' + this.__m + '(' + a.join(', ') + ')');
            },
            onLeave: function (retval) {
              LOG('<- ' + this.__m + ' = ' + retval);
            }
          });
          hooked.push(listener);
          count++;
        } catch (e) {
          LOG('attach failed ' + cls + '.' + name + ': ' + e);
        }
      })(c.name, m.name, m.code, m.argc);
    }
    return count;
  }

  function hookAll(pattern) {
    if (!findAssemblyCSharp()) { LOG('Assembly-CSharp not ready'); return; }
    var infos = listClasses(pattern);
    var count = 0;
    for (var i = 0; i < infos.length; i++) count += hookClassMethods(infos[i]);
    LOG('hooked ' + count + ' methods');
  }

  function unhookAll() {
    for (var i = 0; i < hooked.length; i++) {
      try { hooked[i].detach(); } catch (e) {}
    }
    hooked = [];
    LOG('unhooked');
  }

  function callMethod(className, methodName, argc) {
    if (!findAssemblyCSharp() || !api.classFromName || !api.classGetMethodFromName || !api.runtimeInvoke) {
      LOG('Assembly-CSharp / il2cpp_class_from_name not available');
      return null;
    }
    var ns = Memory.allocUtf8String('');
    var klass = api.classFromName(image, ns, Memory.allocUtf8String(className));
    if (klass.isNull()) { LOG('class not found: ' + className); return null; }
    var mi = api.classGetMethodFromName(klass, Memory.allocUtf8String(methodName), argc);
    if (mi.isNull()) { LOG('method not found: ' + methodName + '/' + argc); return null; }
    var exc = Memory.alloc(Process.pointerSize);
    exc.writePointer(NULL);
    var ret = api.runtimeInvoke(mi, NULL, NULL, exc);
    LOG('called ' + className + '.' + methodName + ' -> ' + ret);
    return ret;
  }

  // ---- ModMenu (the game ships a ModMenu + ModMenuAccess class) -------------
  function hookModMenuOnce() {
    if (menuHooked.length || !findAssemblyCSharp()) return;
    var infos = listClasses('^(ModMenu|ModMenuAccess)$');
    if (!infos.length) {
      LOG('ModMenu class not found in Assembly-CSharp');
      return;
    }
    for (var i = 0; i < infos.length; i++) {
      var c = infos[i];
      var line = 'class ' + c.name + ': ';
      for (var j = 0; j < c.methods.length; j++) line += c.methods[j].name + '(' + c.methods[j].argc + ') ';
      LOG(line);
      var n = hookClassMethods(c);
      menuHooked.push(c.name + ':' + n);
    }
  }

  function toggleModMenu() {
    if (!api) { LOG('ModMenu: IL2CPP API is not exported by libil2cpp.so; run rpc.scanMeta()'); return; }
    if (!findAssemblyCSharp()) { LOG('ModMenu: Assembly-CSharp not ready'); return; }
    hookModMenuOnce();
    var classes = listClasses('^ModMenu$');
    if (!classes.length) { LOG('ModMenu: class not found'); return; }
    var c = classes[0];
    var pick = null;
    for (var i = 0; i < c.methods.length; i++) {
      var m = c.methods[i];
      if (m.argc === 0 && /^(Toggle|Show|Open|Hide|SetActive|Enable|Boot|Awake)/i.test(m.name)) {
        pick = m;
        break;
      }
    }
    if (!pick) {
      LOG('ModMenu: no parameterless toggle-ish method; methods: ' +
          c.methods.map(function (m) { return m.name + '(' + m.argc + ')'; }).join(', '));
      return;
    }
    menuVisible = !menuVisible;
    LOG('ModMenu: calling ' + pick.name + ' (left-controller Y)');
    callMethod('ModMenu', pick.name, pick.argc);
  }

  // ---- Y on the left controller (Android KEYCODE_BUTTON_Y = 100) --------------
  function hookYButton() {
    var pGet = libandroidExp('AInputQueue_getEvent');
    var pType = libandroidExp('AInputEvent_getType');
    var pKeyCode = libandroidExp('AKeyEvent_getKeyCode');
    var pAction = libandroidExp('AKeyEvent_getAction');
    var pRepeat = libandroidExp('AKeyEvent_getRepeatCount');
    if (!pGet || !pType || !pKeyCode || !pAction || !pRepeat) {
      LOG('input queue exports not found (AInputQueue_getEvent etc.)');
      return;
    }
    var fnType = new NativeFunction(pType, 'int', ['pointer']);
    var fnKey = new NativeFunction(pKeyCode, 'int', ['pointer']);
    var fnAction = new NativeFunction(pAction, 'int', ['pointer']);
    var fnRepeat = new NativeFunction(pRepeat, 'int', ['pointer']);
    try {
      Interceptor.attach(pGet, {
        onEnter: function (args) { this.__out = args[1]; },
        onLeave: function () {
          try {
            var ev = this.__out.readPointer();
            if (ev.isNull()) return;
            if (fnType(ev) !== 1) return;               // AINPUT_EVENT_TYPE_KEY
            if (fnKey(ev) !== 100) return;              // AKEYCODE_BUTTON_Y
            if (fnAction(ev) !== 0 || fnRepeat(ev) !== 0) return;  // DOWN, first press
            LOG('Y on the left controller');
            toggleModMenu();
          } catch (e) {}
        }
      });
      LOG('Y (left controller) hooked');
    } catch (e) {
      LOG('Y hook failed: ' + e);
    }
  }

  // libil2cpp.so exports no il2cpp_* API functions on this build (2299 exports,
  // only __start_il2cpp / __stop_il2cpp). libgmw.so ("GillaMetaWrap") decrypts
  // global-metadata.dat in memory, so the decrypted metadata can be found by
  // its standard magic AF 1B B1 FA and dumped for offline parsing.
  function scanDecryptedMetadata() {
    var pat = 'AF 1B B1 FA';
    var ranges = Process.enumerateRanges('r--');
    var found = 0;
    for (var i = 0; i < ranges.length; i++) {
      var r = ranges[i];
      if (r.size > 64 * 1024 * 1024) continue;
      try {
        var hits = Memory.scanSync(r.base, r.size, pat);
        for (var k = 0; k < hits.length; k++) {
          var addr = hits[k].address;
          var ver = addr.add(4).readU32();
          LOG('metadata magic at ' + addr + ' version ' + ver + ' (range ' + r.base + ' size ' + r.size + ')');
          if (ver < 16 || ver > 64) continue;
          var size = 16 * 1024 * 1024;
          try {
            var bytes = addr.readByteArray(size);
            var f = new File('/data/local/tmp/gilla-metadata-decrypted-' + found + '.bin', 'wb');
            f.write(bytes);
            f.flush();
            f.close();
            LOG('wrote /data/local/tmp/gilla-metadata-decrypted-' + found + '.bin (' + size + ' bytes)');
          } catch (e) { LOG('metadata dump failed: ' + e); }
          found++;
          if (found >= 2) break;
        }
      } catch (e) {}
      if (found >= 2) break;
    }
    if (!found) LOG('no decrypted metadata (AF 1B B1 FA) found - try rpc.scanMeta() again later');
    return found;
  }

  function start() {
    if (!initApi()) {
      if (getMod('libil2cpp.so') && apiTries >= 20) {
        LOG('IL2CPP API functions are not exported by libil2cpp.so; ' +
            'dumping the decrypted metadata from memory instead');
        hookYButton();
        scanDecryptedMetadata();
        return;
      }
      if (++apiTries > 600) { LOG('libil2cpp.so never loaded; giving up'); return; }
      setTimeout(start, 500);
      return;
    }
    var dom = api.domainGet();
    if (dom.isNull()) {
      if (++apiTries > 1200) { LOG('IL2CPP domain never came up'); return; }
      setTimeout(start, 500);
      return;
    }
    if (!findAssemblyCSharp()) {
      if (++apiTries > 1200) { LOG('Assembly-CSharp image never came up'); return; }
      setTimeout(start, 500);
      return;
    }
    LOG('IL2CPP ready');
    var text = dumpText();
    LOG('dump:\n' + text);
    try {
      var f = new File('/data/local/tmp/gilla-dump.txt', 'w');
      f.write(text);
      f.flush();
      f.close();
      LOG('dump written to /data/local/tmp/gilla-dump.txt');
    } catch (e) {
      LOG('file write failed: ' + e);
    }
    hookModMenuOnce();
    hookYButton();
  }

  rpc.exports = {
    list: function (pattern) {
      var infos = listClasses(pattern);
      return infos.map(function (c) {
        return {
          name: c.name, ns: c.ns, klass: c.klass.toString(),
          fields: c.fields.map(function (f) { return { name: f.name, offset: f.offset }; }),
          methods: c.methods.map(function (m) { return { name: m.name, argc: m.argc, code: m.code.toString() }; })
        };
      });
    },
    dump: function (pattern) { return dumpText(pattern); },
    hookAll: function (pattern) { hookAll(pattern); return hooked.length; },
    unhookAll: function () { unhookAll(); return true; },
    call: function (cls, method, argc) { var r = callMethod(cls, method, argc || 0); return r ? r.toString() : null; },
    menu: function () { toggleModMenu(); return menuVisible; },
    scanMeta: function () { return scanDecryptedMetadata(); }
  };

  // ---- hide Frida from the game ----------------------------------------------
  // Renames Frida's threads (gum-js-loop / pool-frida / gmain) and serves a
  // filtered /proc/self/maps (lines with frida / gum / linjector removed) to
  // anything that opens it.
  function hideFrida() {
    try {
      var neutral = ['UnityMain', 'GLThread', 'Binder:1_1', 'Worker 0', 'Jit thread'];
      var renamed = 0;
      try {
        var threads = Process.enumerateThreads();
        for (var i = 0; i < threads.length; i++) {
          var p = '/proc/self/task/' + threads[i].id + '/comm';
          var comm = '';
          try { comm = new File(p, 'r').readAll().trim(); } catch (e) {}
          if (/frida|gum|linjector/i.test(comm)) {
            try {
              var tf = new File(p, 'w');
              tf.write(neutral[renamed % neutral.length] + '\n');
              tf.flush();
              tf.close();
              renamed++;
            } catch (e) {}
          }
        }
      } catch (e) {}
      if (renamed) LOG('hideFrida: renamed ' + renamed + ' Frida thread(s)');

      var cleanPath = '/data/local/tmp/.gilla_maps';
      var libc = getMod('libc.so');
      var fnOpen = null;
      var fnClose = null;
      var pOpen = expIn(libc, 'open');
      var pOpenat = expIn(libc, 'openat');
      var pClose = expIn(libc, 'close');
      if (pOpen) fnOpen = new NativeFunction(pOpen, 'int', ['pointer', 'int']);
      if (pClose) fnClose = new NativeFunction(pClose, 'int', ['int']);
      var cleanPtr = Memory.allocUtf8String(cleanPath);
      function writeCleanMaps() {
        try {
          var raw = new File('/proc/self/maps', 'r').readAll();
          var lines = raw.split('\n');
          var out = [];
          for (var j = 0; j < lines.length; j++) {
            var line = lines[j];
            if (!line) continue;
            if (/frida|gum-js|gum_js|linjector|re\.frida/i.test(line)) continue;
            out.push(line);
          }
          var f = new File(cleanPath, 'w');
          f.write(out.join('\n') + '\n');
          f.flush();
          f.close();
        } catch (e) {}
      }
      function isSelfMaps(pp) {
        try {
          if (pp.isNull()) return false;
          var s = pp.readCString();
          if (!s) return false;
          if (s === '/proc/self/maps') return true;
          var m = /^\/proc\/(\d+)\/maps$/.exec(s);
          return !!m && m[1] === String(Process.id);
        } catch (e) { return false; }
      }
      function hookOpen(fn, pathIndex) {
        if (!fn || !fnOpen) return;
        try {
          Interceptor.attach(fn, {
            onEnter: function (args) {
              this.__maps = isSelfMaps(args[pathIndex]);
              if (this.__maps) writeCleanMaps();
            },
            onLeave: function (retval) {
              if (!this.__maps || !fnOpen) return;
              try {
                var fd = retval.toInt32();
                if (fd < 0) return;
                if (fnClose) fnClose(fd);
                var nfd = fnOpen(cleanPtr, 0);
                if (nfd >= 0) retval.replace(ptr(nfd));
              } catch (e) {}
            }
          });
        } catch (e) {}
      }
      if (pOpenat || pOpen) {
        writeCleanMaps();
        hookOpen(pOpenat, 1);
        hookOpen(pOpen, 0);
        LOG('hideFrida: filtered /proc/self/maps active');
      }
    } catch (e) {
      LOG('hideFrida failed: ' + e);
    }
  }

  // Handy from the frida CLI prompt (the script is an IIFE, so expose these).
  globalThis.gillaMod = {
    scanMeta: scanDecryptedMetadata,
    menu: toggleModMenu,
    dump: dumpText,
    list: listClasses,
    hookAll: hookAll,
    unhookAll: unhookAll,
    call: callMethod,
    hideFrida: hideFrida
  };

  LOG('script loaded');
  hideFrida();
  start();
})();
