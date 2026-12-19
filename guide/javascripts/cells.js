// Terminal samples mix Korean and box-drawing characters. Browser fonts do not give Korean exactly two cells,
// so columns and box edges drift. Put every non-ASCII character in a fixed cell: wide ones 2ch, the rest 1ch.
(function () {
  function wide(c) {
    return (c >= 0x1100 && c <= 0x115f) || (c >= 0x2e80 && c <= 0xa4cf) || (c >= 0xac00 && c <= 0xd7a3) ||
           (c >= 0xf900 && c <= 0xfaff) || (c >= 0xfe30 && c <= 0xfe4f) || (c >= 0xff00 && c <= 0xff60) || (c >= 0xffe0 && c <= 0xffe6);
  }
  function fix(root) {
    root.querySelectorAll('pre code').forEach(function (code) {
      if (code.dataset.cells) return;
      code.dataset.cells = '1';
      var walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT), nodes = [], n;
      while ((n = walker.nextNode())) if (/[^\x00-\x7f]/.test(n.nodeValue)) nodes.push(n);
      nodes.forEach(function (node) {
        var frag = document.createDocumentFragment(), run = '';
        Array.from(node.nodeValue).forEach(function (ch) {
          var c = ch.codePointAt(0);
          if (c < 0x80) { run += ch; return; }
          if (run) { frag.appendChild(document.createTextNode(run)); run = ''; }
          var s = document.createElement('span');
          s.className = wide(c) ? 'cell2' : 'cell1';
          s.textContent = ch;
          frag.appendChild(s);
        });
        if (run) frag.appendChild(document.createTextNode(run));
        node.parentNode.replaceChild(frag, node);
      });
    });
  }
  if (window.document$ && window.document$.subscribe) window.document$.subscribe(function () { fix(document); });
  else if (document.readyState !== 'loading') fix(document);
  else document.addEventListener('DOMContentLoaded', function () { fix(document); });
})();
