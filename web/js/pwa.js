// 설치형 웹(#334): 서비스 워커 등록. 목 모드(?mock=1)나 ?nosw=1 이면 등록하지 않고 이미 있는 것을 지운다.
(function () {
  if (!('serviceWorker' in navigator)) return;
  const q = new URLSearchParams(location.search);
  if (q.get('nosw') === '1' || q.get('mock') === '1') {
    navigator.serviceWorker.getRegistrations().then((rs) => rs.forEach((r) => r.unregister())).catch(() => {});
    return;
  }
  window.addEventListener('load', () => { navigator.serviceWorker.register('sw.js').catch(() => {}); });
}());
