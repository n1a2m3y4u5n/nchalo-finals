// 로그인 첫 화면 (PC 왼쪽: 홍대·연남 패키지 경로 지도, 움직임 없음. 모바일은 기존 유지).
// 소셜 버튼은 각 사의 버튼 지침대로 그리되 실제로 연결하지 않는다: 누르면 시트가 "시연판이라 연결하지 않았다"고 알리고
// 데모 계정으로 들어간다. "데모로 둘러보기"는 바로 데모 계정으로 들어간다. 들어가면 늘 쓰던 첫 진입(공연·집 고르기)과 홈으로 이어진다.
import { tt } from '../i18n.js';
import { openSheet, closeSheet } from '../ui.js';
import { getAuth, startFreshDemo } from '../auth.js';
import { mountLoginMap } from '../login-map.js';

const KAKAO = '<svg class="lg-ico" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="#000" fill-opacity=".9" d="M12 3C6.48 3 2 6.58 2 11c0 2.84 1.87 5.33 4.69 6.75l-.95 3.5c-.08.3.26.54.52.37L10.9 19.2c.36.04.73.06 1.1.06 5.52 0 10-3.58 10-8S17.52 3 12 3z"/></svg>';
const NAVER = '<svg class="lg-ico" viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path fill="#fff" d="M13.56 10.7 6.2 0H0v20h6.44V9.3L13.8 20H20V0h-6.44z"/></svg>';
const GOOGLE = '<svg class="lg-ico" viewBox="0 0 48 48" width="20" height="20" aria-hidden="true"><path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/><path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/><path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/><path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>';

// 들어갈 때마다 새 사용자처럼: 새 데모 세션(예약·취향 없음) + 이 기기의 앱 기록을 비우고 첫 진입(설문)부터 시작한다.
let entering = false;
function enter() {
  if (entering) return;
  entering = true;
  closeSheet('login', { go: true });
  startFreshDemo();
}

export async function render(root) {
  if (getAuth()) { location.replace('#/start'); return undefined; }
  root.innerHTML = `
  <div class="scr scr-login lg">
    <div class="lg-art" aria-hidden="true">
      <p class="lg-area">홍대·연남</p>
    </div>
    <section class="lg-main" aria-labelledby="lg-h">
      <div class="lg-col">
        <p class="lg-brand"><img src="assets/logo-ticket.svg" alt="" width="54" height="36"><span>N차로</span></p>
        <img class="lg-malang" src="assets/mascot/malang-home.svg" alt="" width="128" height="128">
        <div class="lg-mid">
          <h1 class="lg-h" id="lg-h">${tt('1차는 핫플에서,<br>2차는 골목에서,<br>집에는 같이', 'Hotspot first,<br>a back-alley next,<br>home together')}</h1>
          <div class="lg-btns">
            <button type="button" class="lg-sns lg-kakao" data-sns="kakao">${KAKAO}<span>${tt('카카오로 시작하기', 'Continue with Kakao')}</span></button>
            <button type="button" class="lg-sns lg-naver" data-sns="naver">${NAVER}<span>${tt('네이버로 시작하기', 'Continue with Naver')}</span></button>
            <button type="button" class="lg-sns lg-google" data-sns="google">${GOOGLE}<span>${tt('구글로 시작하기', 'Continue with Google')}</span></button>
            <button type="button" class="btn btn-primary btn-block lg-demo" data-demo>${tt('데모로 둘러보기', 'Explore the demo')}</button>
          </div>
        </div>
        <p class="lg-note">${tt('시연판이라 실제 계정은 연결하지 않았어요.<br>데모 계정으로 둘러볼 수 있어요.', 'This is a demo build, so no real account is linked.<br>You can look around with a demo account.')}</p>
      </div>
    </section>
  </div>`;

  const stopMap = mountLoginMap(root.querySelector('.lg-art'));

  root.querySelector('[data-demo]').addEventListener('click', enter);
  root.querySelectorAll('[data-sns]').forEach((b) => b.addEventListener('click', () => {
    const dlg = openSheet({
      key: 'login',
      title: tt('시연판에서는 소셜 로그인을 연결하지 않았어요', 'Social sign-in is not connected in this demo'),
      body: `<p class="lg-sheet-p">${tt('데모 계정으로 들어가요. 예약과 동선 기능은 그대로 써 볼 수 있어요.', 'You will go in with a demo account. Booking and routes work as usual.')}</p>`,
      foot: `<button type="button" class="btn btn-primary btn-block" data-enter>${tt('데모로 들어가기', 'Go in with the demo')}</button>`,
    });
    dlg.querySelector('[data-enter]').addEventListener('click', enter);
  }));
  return () => { stopMap(); closeSheet('login', { go: true }); };
}
