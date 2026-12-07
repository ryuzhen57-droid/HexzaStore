async function createInvoice(method = 'tf') {
    const wa = document.getElementById('waInput').value;
    if (!wa) { alert('Masukkan nomor WhatsApp'); return; }
    
    const items = Object.entries(cart).map(([id, qty]) => ({ id, qty }));
    const r = await (await fetch('/api/create-invoice', { 
        method: 'POST', 
        headers: { 'Content-Type': 'application/json' }, 
        body: JSON.stringify({ items, wa }) 
    })).json();
    
    if (r.ok) { 
        // Buat pesan otomatis berdasarkan metode
        let pesan = "Bang Mau beli ";
        const itemList = Object.entries(cart).map(([id, qty]) => {
            const p = cfg.products.find(x => x.id === id);
            return `${p.name} (${qty})`;
        });
        pesan += itemList.join(', ');
        
        if (method === 'qr') {
            pesan += " Qr Dong bang";
        } else {
            pesan += " Tf Dong bang";
        }
        
        // Redirect ke WA dengan pesan otomatis
        const waLink = `https://wa.me/${cfg.wa_number}?text=${encodeURIComponent(pesan)}`;
        window.open(waLink, '_blank');
        
        // Tampilkan invoice di alert (karena belum ada halaman invoice)
        alert(`Invoice ${r.invoice_id} dibuat. Silakan bayar dan upload bukti.`);
        
        // Clear cart
        cart = {};
        renderCart();
        document.getElementById('cartPanel').classList.remove('open');
    } else { 
        alert(r.error); 
    }
}