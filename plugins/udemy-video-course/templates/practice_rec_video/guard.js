// ページの中で動く黒塗り。描かれる前に塗る（撮った後の OCR の代わりではない。OCR の点検は必ず別に回す）。
// クリップボードには書かせない。届かない所: 画像の中の字・閉じた shadow DOM・canvas。
module.exports = ({src, lists}) => {
  const R = new RegExp(src, 'i'), K = 'data-k', P = ['background', 'color', '-webkit-text-fill-color'];
  const paint = e => { if (!e.hasAttribute(K)) { e.setAttribute(K, ''); P.forEach(q => e.style.setProperty(q, '#000', 'important')); } };
  const clear = e => { if (e.hasAttribute(K)) { e.removeAttribute(K); P.forEach(q => e.style.removeProperty(q)); } };
  try { for (const k of ['writeText', 'write']) Object.defineProperty(navigator.clipboard, k, {value: async () => {}}); } catch {}
  const ex = document.execCommand.bind(document); document.execCommand = (c, ...a) => /^(copy|cut)$/i.test(c) ? true : ex(c, ...a);
  document.addEventListener('copy', e => { e.preventDefault(); e.stopImmediatePropagation(); }, true);
  // 入力欄の値の書き換えは DOM の変化として届かないので、値を入れた直後と、描く直前に毎回見る
  const inputs = () => { for (const e of document.querySelectorAll('input,textarea')) (R.test(e.value + ' ' + e.placeholder) ? paint : clear)(e); };
  for (const C of [HTMLInputElement, HTMLTextAreaElement]) { const V = Object.getOwnPropertyDescriptor(C.prototype, 'value');
    Object.defineProperty(C.prototype, 'value', {...V, set(x) { V.set.call(this, x); (R.test(x + ' ' + this.placeholder) ? paint : clear)(this); }}); }
  // 塗った欄の字を選ぶと、黒の上に浮き出る
  const css = () => { const h = document.head || document.documentElement; if (h && !document.getElementById('k-sel')) { const s = document.createElement('style'); s.id = 'k-sel';
    s.textContent = `[${K}]::selection,[${K}] *::selection{background:#000!important;color:#000!important;-webkit-text-fill-color:#000!important}[${K}] *{color:#000!important;background:#000!important}`; h.append(s); } };
  const all = () => { css(); inputs();
    // 一覧は、映してよい名前（keep）以外を塗る
    for (const l of lists) if (new RegExp(l.host).test(location.host)) for (const e of document.querySelectorAll(l.selector)) if (e.textContent.trim() && !new RegExp(l.keep).test(e.textContent)) paint(e);
    const w = document.createTreeWalker(document.body || document, 4); let n;
    while (n = w.nextNode()) if (R.test(n.data) && n.parentElement && !/^(SCRIPT|STYLE|TEXTAREA)$/.test(n.parentElement.tagName)) paint(n.parentElement);
    // 語が複数の要素に分かれているとき（強調の札など）
    for (const e of document.querySelectorAll('a,td,li,p,span,button,h1,h2,h3,label')) if (!e.hasAttribute(K) && e.children.length && e.textContent.length < 200 && R.test(e.textContent)) paint(e); };
  new MutationObserver(all).observe(document, {subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['value', 'placeholder']});
  setInterval(all, 120); const loop = () => { inputs(); requestAnimationFrame(loop); }; requestAnimationFrame(loop);
};
