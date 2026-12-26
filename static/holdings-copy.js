/* 持股頁「複製持股」：把持股整理成文字放進剪貼簿，方便貼給別人或 AI 看。 */
(function () {
  if (window.__holdingsCopy) return;
  window.__holdingsCopy = true;

  function load() {
    return fetch('/web/api/holdings-text', {credentials: 'same-origin'}).then(function (response) {
      if (!response.ok) throw new Error('holdings-text ' + response.status);
      return response.text();
    });
  }

  /* iPhone 只准在手指按下的當下動剪貼簿，所以先把「還在路上的文字」交給它。 */
  function copy(text) {
    if (window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
      return navigator.clipboard.write([new ClipboardItem({'text/plain': text.then(function (value) {
        return new Blob([value], {type: 'text/plain'});
      })})]).catch(function () { return text.then(write); });
    }
    return text.then(write);
  }

  function write(value) {
    if (navigator.clipboard) return navigator.clipboard.writeText(value).catch(function () { return old(value); });
    return old(value);
  }

  function old(value) {
    var box = document.createElement('textarea');
    box.value = value;
    box.setAttribute('readonly', '');
    box.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
    document.body.appendChild(box);
    box.select();
    box.setSelectionRange(0, value.length);
    var done = document.execCommand('copy');
    box.remove();
    if (!done) throw new Error('copy');
  }

  document.addEventListener('click', function (event) {
    var button = event.target.closest && event.target.closest('[data-holdings-copy]');
    if (!button || button.disabled) return;
    var label = button.textContent;
    button.disabled = true;
    button.textContent = '整理中…';
    copy(load()).then(function () { button.textContent = '已複製'; }, function () { button.textContent = '複製失敗，再試一次'; })
      .then(function () { setTimeout(function () { button.disabled = false; button.textContent = label; }, 1800); });
  });
})();
