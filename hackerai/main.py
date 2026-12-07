<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="csrf-token" content="{{ csrf_token() }}">
<title>HEXZASTORE</title>
<style>
*{margin:0;padding:0;box-sizing:border-box;font-family:Inter,"Segoe UI Variable","Segoe UI",sans-serif}
body{background:#050505;color:#eaeaea;overflow-x:hidden;min-height:100vh}
body.intro-open{overflow:hidden}
body.auth-open{overflow:hidden}
a{text-decoration:none;color:inherit}
::-webkit-scrollbar{width:8px}::-webkit-scrollbar-thumb{background:#ff2a55;border-radius:4px}
[hidden]{display:none!important}

/* ===== ASCII EYE INTRO ===== */
#landing{position:fixed;inset:0;z-index:9999;overflow:hidden;background:#010203;transition:opacity 0.8s}
#landing.hidden{opacity:0;pointer-events:none}
.eye-scene{position:absolute;inset:0;pointer-events:none}
#eyeCanvas{display:block;width:100%;height:100%}
.continue-btn{position:absolute;z-index:2;top:50%;left:50%;display:inline-flex;align-items:center;gap:16px;
              padding:22px 52px;border:1px solid transparent;border-radius:999px;
              color:#ff2a55;background:linear-gradient(#11121a,#11121a) padding-box,linear-gradient(110deg,#ff2a55,#ff8198) border-box;
              font-family:Inter,"Segoe UI Variable","Segoe UI",sans-serif;font-size:18px;font-weight:750;
              letter-spacing:3px;cursor:pointer;opacity:0;transform:translate(-50%,-50%);
              animation:buttonReveal .8s 6s ease-out forwards;
              box-shadow:0 8px 32px #ff2a5533,0 0 22px #ff2a5522;transition:transform .2s,box-shadow .2s,filter .2s}
.continue-btn::after{content:"→";font-size:22px;line-height:1;letter-spacing:0;transition:transform .2s}
.continue-btn:hover{color:#ff8198;transform:translate(-50%,-50%) scale(1.045);box-shadow:0 10px 38px #ff2a5577;filter:brightness(1.12)}
.continue-btn:hover::after{transform:translateX(3px)}
.continue-btn:focus-visible{outline:2px solid #fff;outline-offset:4px}
@keyframes buttonReveal{from{opacity:0;transform:translate(-50%,-46%)}to{opacity:1;transform:translate(-50%,-50%)}}
@media(max-width:600px){.continue-btn{padding:18px 42px;font-size:16px}}
@media(prefers-reduced-motion:reduce){.continue-btn{animation:none;opacity:1}}

/* ===== STORE ORBIT ===== */
.store-orbit{position:fixed;right:clamp(22px,5vw,76px);bottom:clamp(24px,6vh,64px);z-index:1;width:176px;height:176px;pointer-events:none;opacity:.24}
body.intro-open .store-orbit{display:none}
.orbit-ring{position:absolute;border:1px solid #9bb8ff55;border-radius:50%;transform-origin:center}
.orbit-ring--outer{inset:23px 0;transform:rotate(-25deg);animation:orbitSpin 26s linear infinite}
.orbit-ring--inner{inset:42px 18px;border-color:#ff456755;border-style:dashed;animation:orbitSpin 19s linear infinite reverse}
.orbit-satellite{position:absolute;left:50%;top:-12px;display:grid;place-items:center;width:25px;height:25px;color:#ff91a4;background:#090a12;border:1px solid #ff718855;border-radius:50%;box-shadow:0 0 16px #ff456744;transform:translateX(-50%)}
.orbit-satellite svg{width:14px;height:14px;fill:currentColor}
.orbit-dot{position:absolute;right:9px;top:50%;width:7px;height:7px;background:#9bb8ff;border-radius:50%;box-shadow:0 0 12px #9bb8ff}
.orbit-core{position:absolute;left:50%;top:50%;width:8px;height:8px;border-radius:50%;background:#ff4567;box-shadow:0 0 22px #ff4567;transform:translate(-50%,-50%);animation:corePulse 2.8s ease-in-out infinite}
@keyframes orbitSpin{to{transform:rotate(335deg)}}
@keyframes corePulse{50%{opacity:.42;transform:translate(-50%,-50%) scale(.72)}}

/* ===== NAVBAR ===== */
.navbar{display:flex;justify-content:space-between;align-items:center;padding:16px 30px;background:rgba(5,5,5,0.95);border-bottom:1px solid #1a1a1a;position:sticky;top:0;z-index:100}
.nav-left{display:flex;align-items:center;gap:12px}
.nav-actions{display:flex;align-items:center;gap:18px}
.language-select{padding:9px 30px 9px 12px;border:1px solid #ffffff1a;border-radius:999px;background:#11121a;color:#dfe3f3;font-size:11px;font-weight:700;cursor:pointer}
.language-select:focus-visible{outline:2px solid #ff2a55;outline-offset:3px}
.account-button{display:flex;align-items:center;gap:8px;padding:9px 14px;border:1px solid #ffffff1a;border-radius:999px;background:#11121a;color:#dfe3f3;font-size:11px;font-weight:750;letter-spacing:.7px;cursor:pointer;transition:border-color .2s,background .2s,transform .2s}
.account-button:hover{border-color:#9bb8ff77;background:#191b29;transform:translateY(-1px)}
.account-button svg{width:16px;height:16px;flex:none;color:#9bb8ff}
.account-button:focus-visible{outline:2px solid #9bb8ff;outline-offset:3px}
.profile-img{width:44px;height:44px;border-radius:50%;object-fit:cover;border:none}
.logo{font-weight:800;font-size:20px;color:#ff2a55;text-shadow:0 0 10px #ff2a55;letter-spacing:2px}
.menu-icon{font-size:28px;cursor:pointer;color:#fff;transition:0.2s}
.menu-icon:hover{color:#ff2a55;transform:scale(1.1)}
.menu-dropdown{display:none;position:absolute;top:68px;right:30px;background:#0d0d0d;border:1px solid #2a2a2a;border-radius:12px;width:250px;max-height:calc(100vh - 90px);overflow-y:auto;flex-direction:column;padding:8px;z-index:200}
.menu-dropdown a{padding:14px 16px;color:#bbb;border-bottom:1px solid #1a1a1a;transition:0.2s;font-size:13px;font-weight:600;cursor:pointer;border-radius:8px}
.menu-dropdown a:hover{color:#ff2a55;background:#1a1a1a}
.menu-dropdown a:last-child{border-bottom:none;color:#9bb8ff}

/* ===== PAGES ===== */
.page{display:none;position:relative;z-index:2;padding:40px 20px;max-width:1200px;margin:auto;min-height:calc(100vh - 80px)}
.page.active{display:block}
h1,h2{color:#ff2a55;margin-bottom:20px;letter-spacing:1px}
h1{font-size:28px}
.page p{color:#aaa;line-height:1.8;font-size:14px}

/* ===== DASHBOARD ===== */
.produk-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:20px;margin-top:20px}
.kartu{background:linear-gradient(160deg,#0e0e0e,#080808);border:1px solid #1e1e1e;border-radius:16px;padding:22px;transition:0.3s;position:relative}
.kartu:hover{transform:translateY(-5px);border-color:#ff2a55;box-shadow:0 0 32px #ff2a5533}
.kartu h3{color:#ff2a55;font-size:15px;letter-spacing:1px}
.kartu .desc{color:#888;font-size:12px;margin:4px 0 10px}
.kartu .harga{font-size:24px;font-weight:800;color:#9bb8ff;margin:10px 0}
.kartu .min{font-size:12px;color:#ff2a55;margin-bottom:8px}
.stock-refresh-info{display:flex;justify-content:space-between;align-items:center;gap:8px;min-height:16px;margin-top:12px;font-size:11px}
.stock-refresh-status{margin:0;color:#85889a;text-align:left}
.stock-refresh-countdown{margin:0;color:#85889a;text-align:right;font-variant-numeric:tabular-nums}
.stock-refresh-status.error{color:#ff9baa}
.account-gallery{display:flex;gap:8px;overflow-x:auto;margin-bottom:12px}
.account-gallery img{flex:0 0 auto;width:150px;height:120px;object-fit:cover;border-radius:10px;border:1px solid #252525}
.account-status-badge{display:inline-flex;align-items:center;gap:7px;padding:6px 10px;border:1px solid currentColor;border-radius:999px;font-size:9px;font-weight:850;letter-spacing:1px;backdrop-filter:blur(8px);box-shadow:inset 0 1px #ffffff12,0 5px 16px #0005}
.account-status-available{color:#7de8bd;background:linear-gradient(120deg,#1c9a7030,#7de8bd0d)}
.account-status-reserved{color:#ffd47d;background:linear-gradient(120deg,#c9892930,#ffd47d0d)}
.account-status-sold{color:#ff91a4;background:linear-gradient(120deg,#cf315630,#ff91a40d)}
.account-status-icon{display:inline-flex;align-items:center;justify-content:center;width:14px;height:14px;flex:none}
.account-status-icon svg{width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.account-buy-btn{display:grid;grid-template-columns:32px minmax(0,1fr) 32px;align-items:center;gap:10px;width:100%;min-height:54px;margin-top:16px;padding:9px 12px;border:1px solid #ff8198;border-radius:13px;background:linear-gradient(110deg,#ff4567,#d93b70);color:#fff;font-size:12px;font-weight:850;letter-spacing:1.2px;cursor:pointer;box-shadow:0 10px 24px #ff45672b;transition:transform .2s,box-shadow .2s,filter .2s}
.account-buy-icon,.account-buy-arrow{display:grid;place-items:center;width:32px;height:32px}
.account-buy-icon{border:1px solid #ffffff42;border-radius:10px;background:#ffffff1a}
.account-buy-btn svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.account-buy-label{text-align:center}
.account-buy-arrow{opacity:.82;transition:transform .2s,opacity .2s}
.account-buy-btn:hover{transform:translateY(-2px);filter:brightness(1.12);box-shadow:0 14px 30px #ff456744}
.account-buy-btn:hover .account-buy-arrow{transform:translateX(3px);opacity:1}
.account-buy-btn:active{transform:translateY(0) scale(.99)}
.account-buy-btn:focus-visible{outline:2px solid #fff;outline-offset:4px}
.account-details{display:grid;gap:8px;color:#aaa;font-size:12px;margin:12px 0}
.account-details strong{color:#ddd}
.account-tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.account-tag{padding:4px 8px;border:1px solid #333;border-radius:99px;color:#9bb8ff;font-size:11px}
.account-unavailable{color:#ff9baa;font-size:12px;font-weight:700}
.account-filters{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:20px 0;padding:16px;border:1px solid #ffffff14;border-radius:14px;background:#0b0c12}
.account-filters label{display:grid;gap:6px;color:#9da0b2;font-size:11px}
.account-filters input,.account-filters select{width:100%;min-width:0;padding:10px;border:1px solid #292a35;border-radius:8px;background:#080910;color:#eee;font-size:12px}
.orders-list{display:grid;gap:12px;margin-top:18px}
.order-card{padding:16px;border:1px solid #252631;border-radius:12px;background:#0b0c12}
.order-card-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
.order-card h3{color:#f2f3ff;font-size:14px}
.order-card p{margin-top:7px;color:#a6a8b7;font-size:12px}
.order-status{display:inline-flex;padding:5px 9px;border:1px solid #9bb8ff55;border-radius:999px;color:#9bb8ff;font-size:10px;font-weight:800}
.order-link{display:inline-flex;margin-top:12px;padding:8px 12px;border:1px solid #ff456766;border-radius:8px;color:#ff8198;font-size:11px;font-weight:800}
.coming-soon-panel{position:relative;isolation:isolate;display:grid;place-items:center;min-height:240px;overflow:hidden;border:1px solid #ffffff16;border-radius:20px;background:radial-gradient(ellipse at 50% 0%,#ff45671c,transparent 58%),#0b0c12;box-shadow:0 20px 55px #0006}
.coming-soon-panel p{color:#f4f5ff;font-size:clamp(22px,4vw,32px);font-weight:850;letter-spacing:2px;text-shadow:0 0 24px #ff456755}
.coming-soon-orbit{position:absolute;z-index:-1;width:150px;height:150px;border:1px solid #ff718833;border-radius:50%;box-shadow:0 0 0 24px #ff71880b,0 0 0 48px #ff718807}
.ip-checker-tool{padding:clamp(18px,4vw,30px);border:1px solid #ffffff16;border-radius:18px;background:linear-gradient(145deg,#11121b,#090a10)}
.ip-checker-form{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;align-items:end}
.ip-checker-form label{display:grid;gap:8px;color:#b5b7c7;font-size:12px}
.ip-checker-form input{width:100%;padding:13px 14px;border:1px solid #ffffff22;border-radius:10px;background:#080910;color:#f4f5ff;font-size:14px}
.ip-checker-form button,.ip-map-button{min-height:44px;padding:11px 16px;border:1px solid #ff819855;border-radius:10px;background:linear-gradient(110deg,#ff4567,#d93b70);color:#fff;font-size:11px;font-weight:850;letter-spacing:.8px;cursor:pointer}
.ip-checker-form button:disabled{opacity:.55;cursor:wait}
.ip-checker-note,.ip-map-note{margin-top:12px;color:#8f92a4;font-size:11px!important;line-height:1.6!important}
.ip-checker-message{min-height:20px;margin-top:12px;color:#ff9baa;font-size:12px}
.ip-results{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin-top:20px}
.ip-results-heading{grid-column:1/-1;margin:4px 0;color:#ff8198;font-size:14px;letter-spacing:1px}
.ip-result-item{padding:13px;border:1px solid #ffffff12;border-radius:10px;background:#080910}
.ip-result-item span{display:block;color:#82869a;font-size:10px;font-weight:750;letter-spacing:.8px}
.ip-result-item strong{display:block;margin-top:6px;color:#f1f2fb;font-size:14px;overflow-wrap:anywhere}
.ip-map-panel{grid-column:1/-1;margin-top:6px;padding:14px;border:1px solid #ffffff12;border-radius:12px;background:#080910}
.ip-map-panel h3{margin:0;color:#ff8198;font-size:12px;letter-spacing:.8px}
.ip-map-panel iframe{display:block;width:100%;height:250px;margin-top:12px;border:0;border-radius:9px}
@media(max-width:520px){.ip-checker-form{grid-template-columns:1fr}.ip-checker-form button{width:100%}}
.stok-indikator{display:flex;align-items:center;gap:6px;font-size:12px;color:#888;margin-bottom:12px}
.dot{width:10px;height:10px;border-radius:50%;animation:blink 1.5s infinite}
.dot-available{background:#9bb8ff;box-shadow:0 0 8px #9bb8ff66}
.dot-red{background:#ff2a55;box-shadow:0 0 10px #ff2a55}
@keyframes blink{0%,100%{opacity:1}50%{opacity:0.3}}
.qty-row{display:flex;gap:8px}
.qty-row input{width:60px;padding:8px;background:#050505;border:1px solid #222;color:#eee;border-radius:8px;text-align:center}
.qty-row button{flex:1;padding:10px;background:#ff2a55;border:none;color:white;font-weight:bold;border-radius:8px;cursor:pointer;transition:0.2s;letter-spacing:1px}
.qty-row button:hover{background:#ff4068}
.qty-row button:disabled{background:#333;cursor:not-allowed}

/* ===== VIDEO TUTORIAL ===== */
.video-box{max-width:800px;margin:20px auto;border-radius:16px;overflow:hidden;border:2px solid #ff2a55}
.video-box iframe,.video-box video{width:100%;height:400px;border:none;display:block}
@media(max-width:600px){.video-box iframe,.video-box video{height:220px}}

/* ===== TABS ===== */
.tabs{display:flex;gap:10px;margin-bottom:20px;flex-wrap:wrap}
.tabs button{padding:10px 20px;background:#1a1a1a;border:1px solid #2a2a2a;color:#aaa;border-radius:8px;cursor:pointer;font-weight:600;transition:0.2s}
.tabs button.active{background:#ff2a55;color:#fff;border-color:#ff2a55}

/* ===== CONTENT BOXES ===== */
.box{background:#0d0d0d;border:1px solid #1e1e1e;border-radius:12px;padding:24px}

/* ===== SPIN WHEEL ===== */
.wheel-container{position:relative;isolation:isolate;overflow:hidden;padding:clamp(24px,5vw,52px);background:radial-gradient(ellipse at 18% 0%,#42203b66,transparent 42%),linear-gradient(145deg,#11121b,#090a10 72%);border:1px solid #ffffff14;border-radius:26px;box-shadow:0 24px 70px #0008}
.wheel-container::before{content:"";position:absolute;z-index:-1;right:-110px;top:-150px;width:340px;height:340px;border:1px solid #9bb8ff18;border-radius:50%;box-shadow:0 0 0 32px #9bb8ff08,0 0 0 64px #9bb8ff05}
.wheel-heading{margin:0 auto 34px;text-align:center}
.wheel-eyebrow{display:inline-block;margin-bottom:12px;color:#9bb8ff;font-size:10px;font-weight:800;letter-spacing:3px}
.wheel-heading h2{margin:0 0 9px;color:#f5f6ff;font-size:clamp(22px,4vw,32px);letter-spacing:-.6px}
.wheel-heading p{color:#9194a6;font-size:13px}
.wheel-layout{display:flex;align-items:center;justify-content:center;gap:clamp(36px,8vw,100px);max-width:820px;margin:auto}
.wheel-stage{position:relative;display:grid;place-items:center;flex:none;width:clamp(250px,37vw,360px);aspect-ratio:1}
.wheel-stage::before,.wheel-stage::after{content:"";position:absolute;border:1px solid #9bb8ff24;border-radius:50%;inset:4px;animation:stageOrbit 18s linear infinite}
.wheel-stage::after{inset:15px;border-color:#ff456733;border-style:dashed;animation-duration:28s;animation-direction:reverse}
@keyframes stageOrbit{to{transform:rotate(360deg)}}
.wheel-wrapper{position:relative;z-index:1;width:86%;aspect-ratio:1}
.wheel{position:relative;width:100%;height:100%;overflow:hidden;border:7px solid #171824;border-radius:50%;box-shadow:0 0 0 2px #ffffff18,0 0 46px #8b5cf644,inset 0 0 24px #08080d;transition:transform 4.2s cubic-bezier(.12,.78,.15,1);will-change:transform}
.wheel::before{content:"";position:absolute;z-index:2;inset:0;border:1px solid #ffffff55;border-radius:50%;background:radial-gradient(ellipse at 32% 18%,#ffffff22,transparent 54%);pointer-events:none}
.wheel-labels{position:absolute;z-index:1;inset:0}
.wheel-label{position:absolute;display:grid;place-items:center;width:34%;min-height:24px;max-height:2.3em;padding:2px 4px;overflow:hidden;color:#fff;text-align:center;white-space:normal;overflow-wrap:anywhere;line-height:1.1;font-size:clamp(7px,.9vw,10px);font-weight:800;letter-spacing:.1px;text-shadow:0 1px 5px #000b;transform:translate(-50%,-50%)}
.wheel-hub{position:absolute;z-index:3;left:50%;top:50%;display:grid;place-items:center;width:25%;aspect-ratio:1;border:4px solid #252638;border-radius:50%;background:radial-gradient(circle at 35% 28%,#36384d,#10111a 72%);box-shadow:0 0 0 2px #ffffff66,0 4px 16px #000a;transform:translate(-50%,-50%)}
.wheel-hub span{color:#f5f6ff;font-size:clamp(13px,2vw,19px);font-weight:900;letter-spacing:1px}
.wheel-pointer{position:absolute;z-index:5;left:50%;top:-11px;width:34px;height:43px;transform:translateX(-50%);clip-path:polygon(50% 100%,0 0,100% 0);background:linear-gradient(90deg,#ff4567,#ffd18c 52%,#ff4567);filter:drop-shadow(0 3px 5px #000b)}
.wheel-controls{width:min(300px,100%);text-align:left}
.wheel-caption{display:flex;align-items:center;gap:9px;margin-bottom:14px;color:#a6a8b8;font-size:12px}
.wheel-caption-dot{width:8px;height:8px;border-radius:50%;background:#65d6b1;box-shadow:0 0 12px #65d6b1}
.spin-btn{display:flex;align-items:center;justify-content:center;gap:12px;width:100%;margin:16px 0 14px;padding:15px 22px;border:1px solid #ff8ea055;border-radius:13px;background:linear-gradient(110deg,#ff4567,#d93b70 55%,#895fe4);color:#fff;font-size:12px;font-weight:850;letter-spacing:1.6px;cursor:pointer;box-shadow:0 10px 28px #ff45672b;transition:transform .2s,box-shadow .2s,filter .2s}
.spin-btn span{font-size:18px;line-height:1;transition:transform .2s}
.spin-btn:hover:not(:disabled){transform:translateY(-2px);filter:brightness(1.12);box-shadow:0 14px 34px #ff456744}
.spin-btn:hover:not(:disabled) span{transform:translateX(4px)}
.spin-btn:focus-visible{outline:2px solid #fff;outline-offset:4px}
.spin-btn:disabled{background:linear-gradient(110deg,#30313d,#272835);border-color:#ffffff12;color:#858797;cursor:not-allowed;box-shadow:none}
.spin-result{min-height:34px;margin:17px 0 8px;color:#f7d58a;font-size:18px;font-weight:800}
.spin-info{color:#85889a;font-size:11px!important;line-height:1.6!important}
.claim-guide{margin:26px auto 0;padding:18px 20px;max-width:680px;border:1px solid #ffffff16;border-radius:14px;background:#090a10}
.claim-guide h3{margin:0 0 10px;color:#f7d58a;font-size:14px}
.claim-guide ol{padding-left:22px;color:#b8bac8;font-size:12px;line-height:1.9}
@media(max-width:720px){.wheel-layout{flex-direction:column;gap:28px}.wheel-controls{width:min(360px,100%);text-align:center}.wheel-caption{justify-content:center}.wheel-container{padding:26px 18px}}
@media(max-width:430px){.store-orbit{right:12px;bottom:15px;width:116px;height:116px;opacity:.15}.wheel-stage{width:min(82vw,320px)}}
@media(prefers-reduced-motion:reduce){.store-orbit *, .wheel-stage::before,.wheel-stage::after{animation:none!important}.wheel{transition:none}}

/* ===== CART ===== */
.cart-toggle{position:fixed;bottom:30px;right:30px;display:flex;align-items:center;gap:9px;background:linear-gradient(135deg,#ff315d,#d91f49);color:#fff;border:1px solid #ff7a91;padding:13px 18px;border-radius:50px;font-weight:800;cursor:pointer;box-shadow:0 8px 26px #ff2a5555;transition:transform .2s,box-shadow .2s;z-index:150}
.cart-toggle:hover{transform:translateY(-2px);box-shadow:0 11px 30px #ff2a5577}
.cart-toggle:focus-visible{outline:2px solid #fff;outline-offset:3px}
.cart-icon{width:22px;height:22px;flex:none}
.cart-panel{position:fixed;right:-420px;top:0;bottom:0;width:380px;max-width:90vw;background:#0a0a0a;border-left:1px solid #1e1e1e;padding:24px;transition:0.35s;z-index:250;overflow-y:auto}
.cart-panel.open{right:0}
.cart-header{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}
.cart-panel .cart-header h2{color:#ff2a55;margin:0;font-size:20px}
.cart-close{display:grid;place-items:center;width:36px;height:36px;border:1px solid #ffffff20;border-radius:50%;background:#ffffff08;color:#eee;font-size:25px;line-height:1;cursor:pointer}
.cart-close:hover{border-color:#ff2a55;color:#ff2a55}
.cart-close:focus-visible{outline:2px solid #ff2a55;outline-offset:3px}
.cart-item{display:flex;justify-content:space-between;align-items:center;padding:12px 0;border-bottom:1px solid #1a1a1a;font-size:14px}
.cart-item-info{flex:1}
.cart-item-controls{display:flex;align-items:center;gap:6px}
.cart-item-controls button{background:#222;color:#fff;border:1px solid #444;border-radius:6px;padding:2px 8px;cursor:pointer;font-weight:bold;transition:0.2s}
.cart-item-controls button:hover{background:#ff2a55;border-color:#ff2a55}
.cart-item-controls .btn-delete{background:#ff2a5533;border-color:#ff2a5566;color:#ff8198}
.cart-item-controls .btn-delete:hover{background:#ff2a55;color:#fff}
.cart-total{margin-top:20px;padding-top:15px;border-top:2px solid #ff2a55;font-size:20px;font-weight:800;color:#9bb8ff;text-align:right}
.cart-discount{margin-top:16px;color:#79ddb7;text-align:right;font-size:12px;font-weight:700}
.cart-actions{display:flex;flex-direction:column;gap:10px;margin-top:20px}
.cart-actions input{padding:12px;background:#050505;border:1px solid #222;color:#eee;border-radius:8px;font-size:14px;width:100%}
.cart-actions input:disabled{opacity:0.7;cursor:not-allowed}
.cart-actions button{padding:14px;border:none;font-weight:800;border-radius:10px;cursor:pointer;font-size:14px}
.btn-tf{background:#ff2a55;color:white}
.btn-qr{background:#9bb8ff;color:#080b14}

/* ===== CUSTOMER AUTH ===== */
.auth-overlay{position:fixed;inset:0;z-index:1000;display:none;place-items:center;padding:20px;background:#05060bd9;backdrop-filter:blur(12px)}
.auth-overlay.open{display:grid}
.auth-card{position:relative;width:min(440px,100%);max-height:min(90vh,780px);overflow:auto;padding:34px;border:1px solid #ffffff1c;border-radius:22px;background:linear-gradient(145deg,#171824,#0b0c13 72%);box-shadow:0 28px 90px #000b,0 0 42px #8b5cf41c}
.auth-close{position:absolute;top:14px;right:14px;display
