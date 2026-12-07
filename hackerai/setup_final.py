#!/usr/bin/env python3
import os, json

BASE = r"C:\Users\Ryuzhen\hackerai"
PUBLIC = os.path.join(BASE, "public")
ORDERS = os.path.join(BASE, "orders")
os.makedirs(BASE, exist_ok=True)
os.makedirs(PUBLIC, exist_ok=True)
os.makedirs(ORDERS, exist_ok=True)

CONFIG = {
    "wa_number": "6281234567890",
    "qr_image": "",
    "products": [
        {"id": "normal",  "name": "COOKIE NORMAL",  "stock": 0, "price": 0, "min_order": 2,   "desc": ""},
        {"id": "standar", "name": "COOKIE STANDAR", "stock": 0, "price": 0, "min_order": 1,   "desc": ""},
        {"id": "highest", "name": "COOKIE HIGHEST", "stock": 0, "price": 0, "min_order": 1,   "desc": ""},
        {"id": "ress_ol", "name": "RESS NONTRUE OL",    "stock": 0, "price": 0, "min_order": 100, "desc": ""},
        {"id": "ress_fr", "name": "RESS NONTRUE FRESH", "stock": 0, "price": 0, "min_order": 100, "desc": ""}
    ]
}
with open(os.path.join(BASE, "config.json"), "w", encoding="utf-8") as f:
    json.dump(CONFIG, f, indent=2, ensure_ascii=False)

APP_PY = r'''#!/usr/bin/env python3
import os, json
from datetime import datetime
from flask import Flask, request, jsonify, send_from_directory, render_template_string

app = Flask(__name__, static_folder="public", static_url_path="")
BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(BASE, "config.json")
ORDERS = os.path.join(BASE, "orders")
os.makedirs(ORDERS, exist_ok=True)

def load_cfg():
    with open(CONFIG, encoding="utf-8") as f: return json.load(f)

def save_cfg(c):
    with open(CONFIG, "w", encoding="utf-8") as f: json.dump(c, f, indent=2, ensure_ascii=False)

@app.route("/")
def index(): return send_from_directory("public", "index.html")

@app.route("/admin")
def admin(): return render_template_string(ADMIN_HTML)

@app.route("/api/config")
def api_config(): return jsonify(load_cfg())

@app.route("/api/admin/save", methods=["POST"])
def api_admin_save():
    data = request.get_json(force=True) or {}
    cfg = load_cfg()
    if "wa_number" in data: cfg["wa_number"] = str(data["wa_number"])
    if "qr_image" in data: cfg["qr_image"] = data["qr_image"]
    if "products" in data and isinstance(data["products"], list):
        cfg["products"] = data["products"]
    save_cfg(cfg)
    return jsonify({"ok": True, "config": cfg})

@app.route("/api/checkout", methods=["POST"])
def api_checkout():
    data = request.get_json(force=True) or {}
    items = data.get("items", [])
    method = data.get("method", "tf")
    if not items: return jsonify({"ok": False, "error": "keranjang kosong"}), 400
    cfg = load_cfg()
    prod_map = {p["id"]: p for p in cfg["products"]}
    total = 0; lines = []; errors = []
    for it in items:
        pid = it.get("id"); qty = int(it.get("qty", 0))
        p = prod_map.get(pid)
        if not p: errors.append(f"produk {pid} tidak ditemukan"); continue
        if qty < int(p.get("min_order", 1)):
            errors.append(f"{p['name']} minimal {p['min_order']}"); continue
        if qty > int(p.get("stock", 0)):
            errors.append(f"{p['name']} stok tidak cukup (sisa {p['stock']})"); continue
        total += qty * int(p.get("price", 0))
        lines.append(f"- {p['name']} x{qty}")
    if errors: return jsonify({"ok": False, "error": "; ".join(errors)}), 400
    for it in items:
        for p in cfg["products"]:
            if p["id"] == it["id"]:
                p["stock"] = int(p["stock"]) - int(it["qty"])
    save_cfg(cfg)
    order_file = os.path.join(ORDERS, f"order_{datetime.now():%Y%m%d_%H%M%S}.txt")
    with open(order_file, "w", encoding="utf-8") as f:
        f.write(f"METHOD: {method}\n" + "\n".join(lines) + f"\nTOTAL: {total}\n")
    payinfo = "QR (kirim bukti QR)" if method=="qr" else "TF ke DANA 081340314783 a.n. Najwa Adeeva"
    msg = "bang mau beli:\n" + "\n".join(lines) + f"\nTotal: Rp {total:,}".replace(",", ".") + f"\nPembayaran: {payinfo}"
    wa_link = f"https://wa.me/{cfg['wa_number']}?text=" + msg.replace("\n", "%0A").replace(" ", "%20")
    return jsonify({"ok": True, "total": total, "wa_link": wa_link, "order_file": os.path.basename(order_file)})

ADMIN_HTML = """
<!DOCTYPE html><html><head><meta charset="utf-8"><title>ADMIN</title>
<style>
*{margin:0;padding:0;box-sizing:border-box;font-family:'Segoe UI',sans-serif}
body{background:#050505;color:#eee;padding:40px;min-height:100vh}
h1{color:#ff2a55;margin-bottom:24px;letter-spacing:2px}
.card{background:#0d0d0d;border:1px solid #1e1e1e;border-radius:14px;padding:22px;margin-bottom:20px}
.card h3{margin-bottom:14px;color:#9bb8ff;font-size:15px;text-transform:uppercase;letter-spacing:1px}
label{display:block;color:#888;font-size:12px;margin-bottom:4px;margin-top:10px}
input{background:#050505;border:1px solid #222;color:#eee;padding:10px 12px;border-radius:8px;width:100%}
input:focus{outline:none;border-color:#ff2a55}
button{background:#ff2a55;color:#fff;border:0;padding:10px 18px;border-radius:8px;cursor:pointer;font-weight:600;transition:.2s}
button:hover{background:#ff4068;box-shadow:0 0 16px #ff2a5566}
.row{display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:10px;align-items:end;margin-bottom:12px}
.prod-card{background:#111;border:1px solid #1e1e1e;border-radius:10px;padding:14px;margin-bottom:12px}
.prod-card h4{color:#ff2a55;margin-bottom:8px}
.ok{color:#9bb8ff;font-size:13px;margin-top:10px}
</style></head><body>
<h1>HEXZASTORE // ADMIN</h1>
<div class="card">
  <h3>Pengaturan Toko</h3>
  <label>Nomor WhatsApp (62xxx)</label>
  <input id="wa" placeholder="6281234567890">
  <label>URL Gambar QR (opsional)</label>
  <input id="qr" placeholder="https://...">
  <div style="margin-top:14px"><button onclick="saveStore()">Simpan Pengaturan</button></div>
  <div class="ok" id="saveRes"></div>
</div>
<div class="card">
  <h3>Produk</h3>
  <div id="products"></div>
  <div style="margin-top:14px"><button onclick="saveProducts()">Simpan Semua Produk</button></div>
  <div class="ok" id="prodRes"></div>
</div>
<script>
let cfg = {};
async function load(){
  cfg = await (await fetch('/api/config')).json();
  document.getElementById('wa').value = cfg.wa_number;
  document.getElementById('qr').value = cfg.qr_image || '';
  document.getElementById('products').innerHTML = cfg.products.map((p,i)=>`
    <div class="prod-card"><h4>${p.name}</h4>
      <div class="row">
        <div><label>Nama</label><input id="name-${i}" value="${p.name}"></div>
        <div><label>Stok</label><input id="stock-${i}" type="number" value="${p.stock}"></div>
        <div><label>Harga</label><input id="price-${i}" type="number" value="${p.price}"></div>
        <div><label>Min Order</label><input id="min-${i}" type="number" value="${p.min_order}"></div>
      </div></div>`).join('');
}
async function saveStore(){
  await fetch('/api/admin/save', {method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({wa_number: document.getElementById('wa').value, qr_image: document.getElementById('qr').value})});
  document.getElementById('saveRes').textContent = 'Pengaturan tersimpan';
}
async function saveProducts(){
  const products = cfg.products.map((p,i)=>({
    ...p,
    name: document.getElementById('name-'+i).value,
    stock: parseInt(document.getElementById('stock-'+i).value)||0,
    price: parseInt(document.getElementById('price-'+i).value)||0,
    min_order: parseInt(document.getElementById('min-'+i).value)||1
  }));
  const r = await (await fetch('/api/admin/save', {method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({products})})).json();
  cfg = r.config;
  document.getElementById('prodRes').textContent = 'Produk tersimpan';
}
load();
</script></body></html>
"""
from flask import render_template_string

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
'''

PROFILE_URL = "https://cdn.phototourl.com/anon/2026-11-30-930c0da4-da8e-482c-9a81-fa7c3e921089.jpg"

INDEX_HTML = r'''<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>HEXZASTORE</title>
<style>
*{margin:0;padding:0;box-sizing:border-box;font-family:'Segoe UI',sans-serif}
body{background:#050505;color:#eaeaea;min-height:100vh;overflow-x:hidden}
canvas#p{position:fixed;inset:0;z-index:-1}
header{padding:18px 48px;display:flex;justify-content:space-between;align-items:center;
       border-bottom:1px solid #1a1a1a;backdrop-filter:blur(6px);position:sticky;top:0;z-index:10;background:#050505cc}
.brand{display:flex;align-items:center;gap:14px}
.profile{width:46px;height:46px;border-radius:50%;object-fit:cover;border:2px solid #ff2a55;
         box-shadow:0 0 18px #ff2a5566;background:#111}
.logo{font-weight:800;letter-spacing:2px;color:#ff2a55;text-shadow:0 0 18px #ff2a55aa;font-size:18px}
.logo span{color:#9bb8ff}
.cart-btn{background:#1a1a1a;border:1px solid #2a2a2a;color:#eee;padding:10px 16px;border-radius:10px;cursor:pointer}
.cart-btn:hover{border-color:#ff2a55}
main{padding:48px;max-width:1200px;margin:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:22px}
.tier{background:linear-gradient(160deg,#0e0e0e,#080808);border:1px solid #1e1e1e;
      border-radius:18px;padding:26px;position:relative;overflow:hidden;transition:.3s}
.tier:hover{transform:translateY(-5px);border-color:#ff2a55;box-shadow:0 0 32px #ff2a5533}
.tier h3{font-size:19px;letter-spacing:1px}
.tier .price{font-size:30px;font-weight:800;color:#9bb8ff;margin:14px 0}
.tier .stock{color:#888;font-size:13px;margin-bottom:6px}
.tier .min{color:#ff2a55;font-size:12px;margin-bottom:16px}
.tier button{width:100%;background:#ff2a55;color:#fff;border:0;padding:12px;border-radius:10px;
             font-weight:700;cursor:pointer;transition:.2s}
.tier button:hover{background:#ff4068;box-shadow:0 0 20px #ff2a5566}
.pulse{width:8px;height:8px;border-radius:50%;background:#9bb8ff;display:inline-block;
       margin-right:6px;animation:pulse 1.5s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3;transform:scale(1.4)}}
.cart-panel{position:fixed;right:-420px;top:0;bottom:0;width:400px;background:#0a0a0a;
            border-left:1px solid #1e1e1e;padding:26px;transition:.35s;z-index:50;overflow-y:auto}
.cart-panel.open{right:0}
.cart-panel h2{color:#ff2a55;margin-bottom:20px}
.cart-item{display:flex;justify-content:space-between;align-items:center;padding:12px 0;border-bottom:1px solid #1a1a1a}
.qty-ctrl{display:flex;gap:6px;align-items:center}
.qty-ctrl button{width:26px;height:26px;padding:0;background:#1a1a1a;border:1px solid #2a2a2a;color:#eee;border-radius:6px;cursor:pointer}
.cart-total{margin-top:20px;font-size:20px;font-weight:800;color:#9bb8ff}
.cart-actions{margin-top:20px;display:flex;gap:10px}
.cart-actions button{flex:1;padding:12px;border-radius:10px;border:0;font-weight:700;cursor:pointer}
.btn-tf{background:#ff2a55;color:#fff}.btn-qr{background:#9bb8ff;color:#080b14}
.modal-bg{position:fixed;inset:0;background:#000a;backdrop-filter:blur(4px);display:none;
          align-items:center;justify-content:center;z-index:100}
.modal-bg.show{display:flex}
.modal{background:#0d0d0d;border:1px solid #ff2a55;border-radius:16px;padding:28px;
       width:min(420px,90vw);box-shadow:0 0 40px #ff2a5544;position:relative}
.modal h2{color:#ff2a55;margin-bottom:18px;font-size:18px;letter-spacing:1px}
.modal .label{color:#888;font-size:12px;margin-top:14px}
.modal .value{font-size:22px;font-weight:800;color:#9bb8ff;letter-spacing:1px;margin-top:4px}
.modal .holder{color:#eee;font-size:15px;margin-top:4px}
.dana{display:flex;align-items:center;gap:10px;margin:14px 0;
      background:#118eea1a;border:1px solid #118eea55;padding:10px 14px;border-radius:10px}
.dana-logo{width:34px;height:34px;border-radius:8px;background:#118eea;color:#fff;display:flex;
           align-items:center;justify-content:center;font-weight:800;font-size:16px}
.dana-text{color:#7ec8ff;font-size:13px}
.modal-actions{display:flex;gap:10px;margin-top:20px}
.modal-actions button{flex:1;padding:12px;border-radius:10px;border:0;font-weight:700;cursor:pointer}
.copy-btn{background:#1a1a1a;color:#eee}
.wa-btn{background:#9bb8ff;color:#080b14}
.close-x{position:absolute;top:14px;right:16px;background:transparent;border:0;color:#888;
         font-size:22px;cursor:pointer}
.toast{position:fixed;bottom:30px;left:50%;transform:translateX(-50%);background:#111;border:1px solid #ff2a55;
       padding:14px 22px;border-radius:10px;z-index:999;display:none}
.toast.show{display:block;animation:fade .3s}
@keyframes fade{from{opacity:0;transform:translate(-50%,10px)}to{opacity:1;transform:translate(-50%,0)}}
footer{text-align:center;padding:40px;color:#444;font-size:12px}
</style>
</head>
<body>
<canvas id="p"></canvas>
<header>
  <div class="brand">
    <img class="profile" src="__PROFILE_URL__" alt="profile" onerror="this.style.display='none'">
    <div class="logo">HEXZA<span>STORE</span></div>
  </div>
  <button class="cart-btn" onclick="toggleCart()">Keranjang (<span id="cartCount">0</span>)</button>
</header>
<main>
  <div class="grid" id="grid"></div>
</main>
<div class="cart-panel" id="cartPanel">
  <h2>Keranjang</h2>
  <div id="cartItems"><p style="color:#777">Kosong</p></div>
  <div class="cart-total" id="cartTotal">Rp 0</div>
  <div class="cart-actions">
    <button class="btn-tf" onclick="checkout('tf')">Bayar TF</button>
    <button class="btn-qr" onclick="checkout('qr')">Bayar QR</button>
  </div>
</div>
<div class="modal-bg" id="tfModal">
  <div class="modal">
    <button class="close-x" onclick="closeTF()">×</button>
    <h2>PEMBAYARAN TRANSFER</h2>
    <div class="label">Nomor Tujuan</div>
    <div class="value" id="tfNumber">081340314783</div>
    <div class="label">Atas Nama</div>
    <div class="holder">Najwa Adeeva</div>
    <div class="dana">
      <div class="dana-logo">D</div>
      <div><div style="color:#fff;font-weight:700">DANA</div><div class="dana-text">Transfer via aplikasi DANA</div></div>
    </div>
    <div class="modal-actions">
      <button class="copy-btn" onclick="copyNumber()">Salin Nomor</button>
      <button class="wa-btn" onclick="confirmWA('tf')">Konfirmasi WA</button>
    </div>
  </div>
</div>
<div class="toast" id="toast"></div>
<footer>HEXZASTORE 2026</footer>
<script>
let cfg = {}, cart = {};
async function load(){
  cfg = await (await fetch('/api/config?t='+Date.now())).json();
  document.getElementById('grid').innerHTML = cfg.products.map(p=>`
    <div class="tier">
      <h3>${p.name}</h3>
      <div class="price">Rp ${p.price.toLocaleString('id-ID')}</div>
      <div class="stock"><span class="pulse"></span>${p.stock} stok</div>
      <div class="min">Min order: ${p.min_order}</div>
      <button onclick="addToCart('${p.id}')">BELI</button>
    </div>`).join('');
}
function addToCart(id){
  const p = cfg.products.find(x=>x.id===id); if(!p) return;
  cart[id] = (cart[id]||0) + 1;
  toast(`${p.name} ditambahkan`);
  renderCart();
}
function renderCart(){
  const items = Object.entries(cart); let total = 0;
  if(!items.length){ document.getElementById('cartItems').innerHTML = '<p style="color:#777">Kosong</p>'; }
  else {
    document.getElementById('cartItems').innerHTML = items.map(([id,qty])=>{
      const p = cfg.products.find(x=>x.id===id);
      total += qty * p.price;
      return `<div class="cart-item">
        <div><b>${p.name}</b><br><small style="color:#888">Rp ${p.price.toLocaleString('id-ID')} x ${qty}</small></div>
        <div class="qty-ctrl">
          <button onclick="chQty('${id}',-1)">-</button>
          <span>${qty}</span>
          <button onclick="chQty('${id}',1)">+</button>
        </div></div>`;
    }).join('');
  }
  document.getElementById('cartTotal').textContent = 'Rp ' + total.toLocaleString('id-ID');
  document.getElementById('cartCount').textContent = items.reduce((a,[,q])=>a+q,0);
}
function chQty(id,d){ cart[id]=(cart[id]||0)+d; if(cart[id]<=0) delete cart[id]; renderCart(); }
function toggleCart(){ document.getElementById('cartPanel').classList.toggle('open'); }
function toast(msg){ const t=document.getElementById('toast'); t.textContent=msg; t.classList.add('show'); setTimeout(()=>t.classList.remove('show'),2000); }
function openTF(){ document.getElementById('tfModal').classList.add('show'); }
function closeTF(){ document.getElementById('tfModal').classList.remove('show'); }
function copyNumber(){ navigator.clipboard.writeText('081340314783').then(()=>toast('Nomor disalin')); }
async function checkout(method){
  const items = Object.entries(cart).map(([id,qty])=>({id,qty}));
  if(!items.length){ toast('Keranjang kosong'); return; }
  if(method === 'tf'){ openTF(); return; }
  await sendOrder('qr');
}
async function confirmWA(){ closeTF(); await sendOrder('tf'); }
async function sendOrder(method){
  const items = Object.entries(cart).map(([id,qty])=>({id,qty}));
  const r = await (await fetch('/api/checkout', {method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({items, method})})).json();
  if(!r.ok){ toast(r.error); return; }
  cart = {}; renderCart();
  window.open(r.wa_link, '_blank');
  toast('Order dibuat, lanjut ke WhatsApp');
}
const c=document.getElementById('p'),x=c.getContext('2d');let W,H,dots=[];
function rs(){W=c.width=innerWidth;H=c.height=innerHeight}rs();addEventListener('resize',rs);
for(let i=0;i<70;i++)dots.push({x:Math.random()*W,y:Math.random()*H,vx:(Math.random()-.5)*.4,vy:(Math.random()-.5)*.4,r:Math.random()*1.8+.4});
(function loop(){x.clearRect(0,0,W,H);dots.forEach(d=>{d.x+=d.vx;d.y+=d.vy;
  if(d.x<0||d.x>W)d.vx*=-1;if(d.y<0||d.y>H)d.vy*=-1;
  x.beginPath();x.arc(d.x,d.y,d.r,0,7);x.fillStyle='rgba(255,42,85,.6)';x.fill()});
  requestAnimationFrame(loop)})();
load();
</script>
</body>
</html>
'''.replace("__PROFILE_URL__", PROFILE_URL)

with open(os.path.join(BASE, "app.py"), "w", encoding="utf-8") as f:
    f.write(APP_PY)
with open(os.path.join(PUBLIC, "index.html"), "w", encoding="utf-8") as f:
    f.write(INDEX_HTML)

print("====================================")
print(" SETUP SELESAI")
print(f" Folder: {BASE}")
print("====================================")
print("\nLANGKAH BERIKUTNYA (jalankan satu per satu):\n")
print("  cd C:\\Users\\Ryuzhen\\hackerai")
print("  py app.py")
print("\nLalu buka browser:")
print("  Admin     : http://127.0.0.1:5000/admin")
print("  Storefront: http://127.0.0.1:5000")
print("\nDi admin, isi nomor WA & stok & harga, lalu Simpan.")