(function () {
  var MAX_SIZE = 100 * 1024 * 1024;

  var dropZone = document.getElementById('dropZone');
  var fileInput = document.getElementById('fileInput');
  var progressWrap = document.getElementById('progressWrap');
  var progressBar = document.getElementById('progressBar');
  var progressText = document.getElementById('progressText');
  var resultCard = document.getElementById('resultCard');
  var errorMsg = document.getElementById('errorMsg');
  var copyBtn = document.getElementById('copyBtn');
  var goDownload = document.getElementById('goDownload');
  var expiryChips = document.getElementById('expiryChips');
  var maxDownloads = document.getElementById('maxDownloads');
  var historyList = document.getElementById('historyList');
  var historyEmpty = document.getElementById('historyEmpty');
  var clearHistory = document.getElementById('clearHistory');

  var selectedExpiry = '7d';

  function humanSize(b) {
    var size = Number(b), u = ['B', 'KB', 'MB', 'GB'], i = 0;
    while (size >= 1024 && i < u.length - 1) { size /= 1024; i++; }
    return size.toFixed(1) + ' ' + u[i];
  }

  function showError(msg) { errorMsg.textContent = msg; errorMsg.style.display = 'block'; }
  function clearError() { errorMsg.style.display = 'none'; errorMsg.textContent = ''; }

  function handleFile(file) {
    clearError();
    resultCard.style.display = 'none';
    if (!file) return;
    if (file.size === 0) {
      showError('文件不能为空，请选择有内容的文件。');
      return;
    }
    if (file.size > MAX_SIZE) {
      showError('文件过大：' + humanSize(file.size) + '，单个文件不能超过 100MB。');
      return;
    }
    uploadFile(file);
  }

  function uploadFile(file) {
    var fd = new FormData();
    fd.append('file', file);
    fd.append('expiry', selectedExpiry);
    var md = (maxDownloads.value || '').trim();
    if (md) { fd.append('max_downloads', md); }
    var xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/upload');
    progressWrap.style.display = 'block';
    progressBar.style.width = '0%';
    progressText.textContent = '0%';

    xhr.upload.addEventListener('progress', function (e) {
      if (e.lengthComputable) {
        var p = Math.round(e.loaded / e.total * 100);
        progressBar.style.width = p + '%';
        progressText.textContent = p + '% · ' + humanSize(e.loaded) + ' / ' + humanSize(e.total);
      }
    });

    xhr.addEventListener('load', function () {
      var data = null;
      try { data = JSON.parse(xhr.responseText); } catch (e) { data = null; }
      if (xhr.status === 200 && data && data.success) {
        recordHistory(data);
        showResult(data);
      } else {
        progressWrap.style.display = 'none';
        showError((data && data.error) || ('上传失败（状态 ' + xhr.status + '）'));
      }
    });

    xhr.addEventListener('error', function () {
      progressWrap.style.display = 'none';
      showError('网络错误，上传失败，请重试。');
    });

    xhr.send(fd);
  }

  function recordHistory(data) {
    var item = {
      code: data.code,
      filename: data.filename,
      link: data.link,
      size: data.size,
      expires_at: data.expires_at,
      max_downloads: data.max_downloads == null ? null : data.max_downloads,
      remaining: data.max_downloads == null ? null : data.max_downloads,
      uploaded_at: new Date().toLocaleString('zh-CN', { hour12: false })
    };
    window.FSH.add(item);
    renderHistory();
  }

  function showResult(data) {
    progressWrap.style.display = 'none';
    document.getElementById('shareCode').textContent = data.code;
    document.getElementById('shareLink').value = data.link;
    document.getElementById('fileName').textContent = data.filename;
    document.getElementById('fileSize').textContent = humanSize(data.size);
    goDownload.href = '/download?code=' + encodeURIComponent(data.code);
    resultCard.style.display = 'block';
    resultCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function fmtDownloads(item) {
    if (item.max_downloads == null) return '不限';
    var r = item.remaining != null ? item.remaining : item.max_downloads;
    return '剩余 ' + r + ' 次';
  }

  function fmtExpiry(expires_at) {
    if (!expires_at) return '—';
    return expires_at;
  }

  function renderHistory() {
    var list = window.FSH.load();
    historyList.innerHTML = '';
    if (!list.length) {
      historyList.style.display = 'none';
      historyEmpty.style.display = 'block';
      return;
    }
    historyEmpty.style.display = 'none';
    historyList.style.display = 'block';
    list.forEach(function (item) {
      var row = document.createElement('a');
      row.className = 'history-item';
      row.href = '/download?code=' + encodeURIComponent(item.code);
      var left = document.createElement('div');
      left.className = 'hi-main';
      var name = document.createElement('div');
      name.className = 'hi-name';
      name.textContent = item.filename;
      var sub = document.createElement('div');
      sub.className = 'hi-sub';
      sub.textContent = '分享码 ' + item.code + ' · 过期 ' + fmtExpiry(item.expires_at);
      left.appendChild(name);
      left.appendChild(sub);
      var dl = document.createElement('div');
      dl.className = 'hi-dl';
      dl.textContent = fmtDownloads(item);
      row.appendChild(left);
      row.appendChild(dl);
      historyList.appendChild(row);
    });
  }

  ['dragenter', 'dragover'].forEach(function (ev) {
    dropZone.addEventListener(ev, function (e) {
      e.preventDefault(); e.stopPropagation();
      dropZone.classList.add('drag');
    });
  });
  ['dragleave', 'drop'].forEach(function (ev) {
    dropZone.addEventListener(ev, function (e) {
      e.preventDefault(); e.stopPropagation();
      dropZone.classList.remove('drag');
    });
  });
  dropZone.addEventListener('drop', function (e) {
    if (e.dataTransfer && e.dataTransfer.files.length) {
      handleFile(e.dataTransfer.files[0]);
    }
  });
  dropZone.addEventListener('click', function () { fileInput.click(); });
  dropZone.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); }
  });
  fileInput.addEventListener('change', function () {
    if (fileInput.files.length) { handleFile(fileInput.files[0]); }
    fileInput.value = '';
  });

  expiryChips.addEventListener('click', function (e) {
    var btn = e.target.closest('.chip');
    if (!btn) return;
    var chips = expiryChips.querySelectorAll('.chip');
    for (var i = 0; i < chips.length; i++) chips[i].classList.remove('active');
    btn.classList.add('active');
    selectedExpiry = btn.getAttribute('data-expiry');
  });

  copyBtn.addEventListener('click', function () {
    var link = document.getElementById('shareLink').value;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(link).then(function () {
        flashCopy();
      }).catch(function () { fallbackCopy(link); });
    } else {
      fallbackCopy(link);
    }
  });

  function fallbackCopy(text) {
    var el = document.getElementById('shareLink');
    el.select();
    try { document.execCommand('copy'); flashCopy(); } catch (e) {}
    window.getSelection().removeAllRanges();
  }

  function flashCopy() {
    var old = copyBtn.textContent;
    copyBtn.textContent = '已复制';
    setTimeout(function () { copyBtn.textContent = old; }, 1500);
  }

  clearHistory.addEventListener('click', function () {
    window.FSH.clear();
    renderHistory();
  });

  renderHistory();
})();
