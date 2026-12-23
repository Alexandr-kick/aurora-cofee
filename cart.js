window.AuroraCart = (function () {
    const KEY = 'aurora_cart';
    const MIN_DELIVERY = 500;
    const CATALOG = {
        espresso: { id: 'espresso', title: 'Эспрессо', price: 180 },
        cappuccino: { id: 'cappuccino', title: 'Капучино', price: 280 },
        flatwhite: { id: 'flatwhite', title: 'Флэт Уайт', price: 300 },
        raf: { id: 'raf', title: 'Раф с лавандой', price: 340 },
        americano: { id: 'americano', title: 'Американо', price: 220 },
        iced: { id: 'iced', title: 'Айс-латте', price: 320 },
        croissant: { id: 'croissant', title: 'Круассан', price: 220 },
        cheesecake: { id: 'cheesecake', title: 'Чизкейк', price: 390 }
    };

    function read() {
        try {
            const data = JSON.parse(localStorage.getItem(KEY) || '[]');
            return Array.isArray(data) ? data.filter(item => CATALOG[item.id] && item.qty > 0) : [];
        } catch (err) {
            return [];
        }
    }

    function write(items) {
        localStorage.setItem(KEY, JSON.stringify(items));
        updateBadges();
        document.dispatchEvent(new CustomEvent('aurora-cart-change'));
    }

    function add(id, qty) {
        if (!CATALOG[id]) return;
        const items = read();
        const found = items.find(item => item.id === id);
        if (found) found.qty += qty || 1;
        else items.push({ id: id, qty: qty || 1 });
        write(items);
    }

    function setQty(id, qty) {
        const next = Math.max(0, Number(qty) || 0);
        let items = read();
        if (next === 0) items = items.filter(item => item.id !== id);
        else {
            const found = items.find(item => item.id === id);
            if (found) found.qty = next;
        }
        write(items);
    }

    function remove(id) {
        write(read().filter(item => item.id !== id));
    }

    function clear() {
        write([]);
    }

    function detailed() {
        return read().map(item => ({
            id: item.id,
            title: CATALOG[item.id].title,
            price: CATALOG[item.id].price,
            qty: item.qty,
            sum: CATALOG[item.id].price * item.qty
        }));
    }

    function total() {
        return detailed().reduce((sum, item) => sum + item.sum, 0);
    }

    function count() {
        return read().reduce((sum, item) => sum + item.qty, 0);
    }

    function updateBadges() {
        document.querySelectorAll('[data-cart-count]').forEach(el => {
            el.textContent = String(count());
        });
    }

    function formatPrice(value) {
        return value.toLocaleString('ru-RU') + ' ₽';
    }

    document.addEventListener('DOMContentLoaded', updateBadges);

    return {
        CATALOG: CATALOG,
        MIN_DELIVERY: MIN_DELIVERY,
        read: read,
        add: add,
        setQty: setQty,
        remove: remove,
        clear: clear,
        detailed: detailed,
        total: total,
        count: count,
        updateBadges: updateBadges,
        formatPrice: formatPrice
    };
})();
