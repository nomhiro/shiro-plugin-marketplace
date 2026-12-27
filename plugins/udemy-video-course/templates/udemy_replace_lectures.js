// Udemy の講義の動画を、講義を消さずにまとめて差し替えるページ内スクリプト（publish-video-course §3）。
// 実証: 2026-12-27、23本・1本約20秒。講義を消さないので、受講者の進み具合・公開状態・外部リソースは保たれる。
//
// 準備: python scripts/udemy_file_server.py <置き場>（127.0.0.1:8765）。
//       カリキュラムの編集画面（/instructor/course/<id>/manage/curriculum/）を自分のタブで開き、前面に出しておく。
// 使い方:
//   1. このファイルの中身をページで実行する
//   2. window.__V = [{id: <講義のID>, t: '<講義名（全文）>', nn: '01', idx: 2}, ...]   // nn・idx は配信サーバーのフォルダと順番
//   3. await window.__fill()       // 配信サーバーの一覧からファイル名と大きさを入れる。[] が返れば全部そろった。入ったファイル名を講義名と見比べる
//   4. await window.__remember()   // 今の動画の id を控える（差し替わったかの判定に使う）
//   5. まず window.__rep(0, 1) で1本だけ試す → window.__LOG を見る → window.__rep(1, window.__V.length)
//      1回の評価は約45秒で切れるので、__rep は await せずに始め、window.__LOG を短い呼び出しで読む
//   6. 全部の asset.status が 1（処理済み）、length が手元の尺、is_published・is_free が元のままかを読み返す（§6）
// 止まったとき: もう一度 __rep を呼べば、差し替わった講義は飛ばして続きから進む（ページを読み込み直したら __OLD は消える。控え直す前に、済んだ講義を __V から外す）
window.sl = n => new Promise(z => setTimeout(z, n));
window.__LOG = [];
window.__xhr = (url, type) => new Promise((ok, ng) => { const x = new XMLHttpRequest(); x.open('GET', url); if (type) x.responseType = type;
  x.onload = () => ok(x); x.onerror = () => ng(new Error('xhr')); x.send(); });
window.__fill = async () => { const L = {}, miss = [];
  for (const v of window.__V) { L[v.nn] = L[v.nn] || JSON.parse((await window.__xhr(`http://127.0.0.1:8765/list/${v.nn}`)).responseText);
    const f = L[v.nn].find(x => x.i === v.idx); if (f) { v.name = f.name; v.size = f.size; } else miss.push([v.nn, v.idx]); }
  return miss; };
window.__det = async () => { const cid = location.pathname.match(/course\/(\d+)/)[1];
  const j = await (await fetch(`/api-2.0/courses/${cid}/instructor-curriculum-items/?page_size=400&fields[lecture]=title,asset,is_published,is_free&fields[asset]=status,filename,length,id`, {credentials: 'include'})).json();
  const m = {}; for (const i of j.results) if (i._class === 'lecture') m[i.id] = i; return m; };
window.__remember = async () => { const m = await window.__det(); window.__OLD = Object.fromEntries(window.__V.map(v => [v.id, m[v.id].asset])); };
window.__row = t => { const h = [...document.querySelectorAll('button[data-purpose="lecture-collapse-btn"]')]
  .filter(b => b.closest('.js-curriculum-item-handle')?.textContent.includes(t)); return h.length === 1 ? h[0] : null; };
window.__put = async (c, v) => {
  const ins = [...c.querySelectorAll('input[type=file]')];
  const el = ins.find(e => (e.parentElement?.textContent || '').includes('ビデオを選択')) || (ins.length === 1 ? ins[0] : null);
  if (!el) return 'no input ' + ins.length;
  const r = await window.__xhr(`http://127.0.0.1:8765/f/${v.nn}/${v.idx}`, 'blob');
  if (r.status !== 200 || r.response.size !== v.size) return 'bad ' + r.status + ' ' + r.response.size;
  const dt = new DataTransfer(); dt.items.add(new File([r.response], v.name, {type: 'video/mp4'}));
  el.files = dt.files; el.dispatchEvent(new Event('change', {bubbles: true})); return 'ok ' + r.response.size;
};
window.__rep = async (from, to) => {
  for (let i = from; i < to; i++) { const v = window.__V[i]; try {
    const isNew = a => a && a.id !== window.__OLD[v.id]?.id;
    if (isNew((await window.__det())[v.id].asset)) { window.__LOG.push([v.t, '済み']); continue; }
    const b = window.__row(v.t); if (!b) { window.__LOG.push([v.t, '行が1つに決まらない']); break; }
    b.scrollIntoView({block: 'center'});
    const has = () => { let x = b.closest('.js-curriculum-item-handle'); for (let k = 0; k < 4 && x; k++) { const e = x.querySelector('[data-purpose="edit-content-link"]');
      if (e) return x.querySelectorAll('button[data-purpose="lecture-collapse-btn"]').length === 1 ? [x, e] : null; x = x.parentElement; } return null; };
    let h = has(); if (!h) { b.click(); for (let k = 0; k < 20 && !(h = has()); k++) await window.sl(500); }
    if (!h) { window.__LOG.push([v.t, '「コンテンツを編集」が無い']); break; }
    h[1].click(); for (let k = 0; k < 20 && !h[0].querySelector('input[type=file]'); k++) await window.sl(500);
    const r = await window.__put(h[0], v); if (!r.startsWith('ok')) { window.__LOG.push([v.t, r]); break; }
    let a = null; for (let k = 0; k < 100; k++) { a = (await window.__det())[v.id].asset; if (isNew(a)) break; a = null; await window.sl(5000); }
    window.__LOG.push([v.t, r, a ? a.id + ' ' + a.status : '入れ替わらない']); if (!a) break; await window.sl(1500);
  } catch (e) { window.__LOG.push([v.t, 'ERR ' + e]); break; } }
  window.__LOG.push('DONE');
};
