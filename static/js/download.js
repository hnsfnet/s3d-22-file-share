(function () {
  var codeInput = document.getElementById('codeInput');
  var queryBtn = document.getElementById('queryBtn');
  var infoCard = document.getElementById('infoCard');
  var dlBtn = document.getElementById('dlBtn');
  var progressWrap = document.getElementById('progressWrap');
  var progressBar = document.getElementById('progressBar');
  var progressText = document.getElementById('progressText');
  var errorMsg = document.getElementById('errorMsg');
  var current = null;

  function humanSize(b) {
    var size = Number(b), u = ['B', 'KB', 'MB', 'GB'], i = 0;
    while (size >= 1024 && i < u.length - 1) { size /= 1024; i++; }
    return size.toFixed(1) + ' ' + u[i];
  }

  function showError(msg) { errorMsg.textContent = msg; errorMsg.style.display = 'block'; }
  function clearError() { errorMsg.style.display = 'none'; errorMsg.textContent = ''; }

  function query(code) {
    clearError();
    infoCard.style.display = 'none';
    if (!code) return;
    fetch('/api/file/' + encodeURIComponent(code))
      .then(function (r) { return r.json().then(function (d) { return { status: r.status, data: d }; }); })
      .then(function (res) {
        if (res.status === 200 && res.data.success) {
          current = res.data;
          document.getElementById('fileName').textContent = res.data.filename;
          document.getElementById('fileSize').textContent = humanSize(res.data.size);
          document.getElementById('uploadTime').textContent = res.data.upload_time;
          document.getElementById('expiresAt').textContent = res.data.expires_at;
          infoCard.style.display = 'block';
          infoCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        } else {
          showError(res.data.error || '查询失败');
        }
      })
      .catch(function () { showError('网络错误，查询失败。'); });
  }

  queryBtn.addEventListener('click', function () { query(codeInput.value.trim()); });
  codeInput.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') { e.preventDefault(); query(codeInput.value.trim()); }
  });

  function download() {
    if (!current) return;
    clearError();
    var code = current.code || codeInput.value.trim();
    var xhr = new XMLHttpRequest();
    xhr.open('GET', '/d/' + encodeURIComponent(code));
    xhr.responseType = 'blob';
    progressWrap.style.display = 'block';
    progressBar.style.width = '0%';
    progressText.textContent = '准备下载…';

    xhr.addEventListener('progress', function (e) {
      if (e.lengthComputable) {
        var p = Math.round(e.loaded / e.total * 100);
        progressBar.style.width = p + '%';
        progressText.textContent = p + '% · ' + humanSize(e.loaded) + ' / ' + humanSize(e.total);
      }
    });

    xhr.addEventListener('load', function () {
      if (xhr.status === 200) {
        var blob = xhr.response;
        var url = URL.createObjectURL(blob);
        var a = document.createElement('a');
        a.href = url;
        a.download = current.filename || 'download';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        progressText.textContent = '下载完成';
        setTimeout(function () { progressWrap.style.display = 'none'; }, 1500);
      } else {
        progressWrap.style.display = 'none';
        showError('下载失败，文件可能已过期或被删除。');
      }
    });

    xhr.addEventListener('error', function () {
      progressWrap.style.display = 'none';
      showError('网络错误，下载失败。');
    });

    xhr.send();
  }

  dlBtn.addEventListener('click', download);

  var params = new URLSearchParams(location.search);
  var c = params.get('code');
  if (c) { codeInput.value = c; query(c); }
})();
