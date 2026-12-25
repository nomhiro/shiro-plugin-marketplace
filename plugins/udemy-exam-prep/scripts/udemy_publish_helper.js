// 投入した下書きを quiz.csv と全問照合し、一致したときだけテスト名・時間などを変えるヘルパー。
// udemy_publish_server.py が __KEY_JS__（upload_fingerprint.py の KEY_JS）を差し込んで /publish-helper.js として配る。
// Udemy の画面で: eval(await (await fetch('http://127.0.0.1:8778/publish-helper.js')).text()); await __p.load()
// 時間のかかる処理はどれも起動だけして返る。結果は別の呼び出しで __p.last() を読む（1回の実行は45秒まで）。
// 公開のボタンは押さない。
(() => {
  __KEY_JS__
  const BASE = '__BASE__';
  let D = null, state = { running: false, result: null }, saved = false;
  const get = async (url) => {
    const r = await fetch(url, { credentials: 'include' });
    if (!r.ok) throw new Error('GET ' + r.status);
    return r.json();
  };
  const patch = async (url, body) => {
    const csrf = document.cookie.split(';').map(s => s.trim()).find(c => c.startsWith('csrftoken=')).split('=')[1];
    const r = await fetch(url, {
      method: 'PATCH', credentials: 'include',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest' },
      body: JSON.stringify(body),
    });
    return r.ok ? 'PATCH ' + r.status : 'PATCH NG ' + r.status + ' ' + (await r.text()).slice(0, 200);
  };
  const sha = async (s) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s)))]
    .map(x => x.toString(16).padStart(2, '0')).join('').slice(0, 12);
  const quiz = (id) => {
    if (!D) throw new Error('先に await __p.load()');
    const q = D.quizzes[id];
    if (!q) throw new Error('設定に無い quizId ' + id);
    return q;
  };
  const bg = (fn) => {
    if (state.running) return 'busy';
    state = { running: true, result: null };
    fn().then(r => { state = { running: false, result: r }; },
              e => { state = { running: false, result: 'ERROR ' + e.message }; });
    return 'started';
  };
  // 照合値そのものは返さない（16進の並びを含む戻り値は拡張機能に遮断される）。問題番号だけを返す
  const compare = async (id, draft) => {
    const e = quiz(id);
    const j = await get('/api-2.0/quizzes/' + id + '/assessments/?' + (draft ? 'draft=true&' : '')
      + 'page_size=250&fields[assessment]=prompt,correct_response,section');
    const left = {};
    for (const a of j.results) { const h = await sha(keyOf(a)); left[h] = (left[h] || 0) + 1; }
    const miss = [];
    e.keys.forEach((h, i) => { if (left[h] > 0) left[h] -= 1; else miss.push(i + 1); });
    const linked = j.results.filter(a => (a.prompt.explanation || '').includes('<a ')).length;
    const ok = j.count === e.keys.length && j.results.length === j.count && !miss.length && linked === e.linked;
    return { ok, text: (ok ? 'OK' : 'MISMATCH') + ' ' + e.section + (draft ? ' 下書き' : ' 公開中の版')
      + ' | 問題 ' + j.count + '/' + e.keys.length + ' | リンク ' + linked + '/' + e.linked
      + ' | 食い違い ' + miss.length + (miss.length ? '問: ' + miss.slice(0, 20).join(',') : '') };
  };
  const settings = async (id) => {
    const e = quiz(id), keys = Object.keys(e.settings);
    const g = await get('/api-2.0/courses/' + D.courseId + '/quizzes/' + id + '/?fields[quiz]=' + keys.join(','));
    return keys.filter(k => g[k] !== e.settings[k]).map(k => k + ' ' + g[k] + '（設定 ' + e.settings[k] + '）');
  };
  const strip = (h) => txt(h);
  const courseUrl = () => '/api-2.0/courses/' + D.courseId + '/';
  const getCourse = () => get(courseUrl() + '?fields[course]=url,is_published,' + Object.keys(D.course).join(','));

  window.__p = {
    async load() {
      D = await (await fetch(BASE + '/data.json')).json();
      return Object.entries(D.quizzes).map(([id, q]) => id + ' ' + q.section + ' ' + q.keys.length + '問').join(' | ')
        + (D.course ? ' | 講座ページ ' + Object.keys(D.course).join(',') : '');
    },
    last: () => (state.running ? 'running' : state.result),
    // 照合だけ。draft=false なら受講者に見えている版
    check: (id, draft = true) => bg(async () => (await compare(id, draft)).text),
    // 下書きが全問一致したときだけ、テスト名・時間などを変える
    finish: (id) => bg(async () => {
      const c = await compare(id, true);
      if (!c.ok) return c.text + ' | 設定は変えていない';
      return c.text + ' | ' + await patch('/api-2.0/courses/' + D.courseId + '/quizzes/' + id + '/', quiz(id).settings);
    }),
    // 公開したあと: 受講者に見えている版の問題と、テスト名・時間などを確かめる
    verify: (id) => bg(async () => {
      const c = await compare(id, false), s = await settings(id);
      return c.text + ' | 設定 ' + (s.length ? 'NG ' + s.join(', ') : 'OK');
    }),
    // 講座ページ: 今の文面をファイルに保存する。保存できるまで courseApply は動かない
    courseSave: () => bg(async () => {
      if (!D.course) return '設定に course が無い';
      const r = await fetch(BASE + '/save/course', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(await getCourse()) });
      saved = r.ok;
      return (r.ok ? '保存した ' : '保存できない ') + await r.text();
    }),
    courseApply: () => bg(async () => {
      if (!saved) return '先に courseSave で元の文面を保存する';
      const p = await patch(courseUrl(), D.course);
      if (!p.startsWith('PATCH 2')) return p;
      const g = await getCourse();
      const bad = Object.keys(D.course).filter(k => (k === 'description' ? strip(g[k]) !== strip(D.course[k])
        : k.endsWith('_data') ? JSON.stringify((g[k] || {}).items) !== JSON.stringify(D.course[k].items)
          : g[k] !== D.course[k]));
      return p + ' | 読み戻し ' + (bad.length ? 'NG ' + bad.join(',') : 'OK') + ' | URL ' + g.url;
    }),
  };
})();
'ready'
