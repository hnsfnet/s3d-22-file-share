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
    if (file.size > MAX_SIZE) {
      showError('文件过大：' + humanSize(file.size) + '，单个文件不能超过 100MB。');
      return;
    }
    uploadFile(file);
  }

  function uploadFile(file) {
    var fd = new FormData();
    fd.append('file', file);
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
})();
