async function listDevices(remove) {
    const target = document.getElementById('devices');
    try {
        const data = await api('/devices', remove ? {remove} : {});
        if (data.status !== 'success') throw new Error(data.message);
        target.replaceChildren();
        for (const device of data.devices) {
            const row = document.createElement('article');
            const seen = new Date(device.seen * 1000).toLocaleTimeString();
            row.textContent = device.address + ' · ' + seen;
            if (device.current) {
                row.append(' · This device');
            } else {
                const button = document.createElement('button');
                button.textContent = 'Sign out device';
                button.onclick = () => listDevices(device.id);
                row.append(button);
            }
            target.append(row);
        }
    } catch {
        target.textContent = 'Unable to update devices. Refresh to try again.';
    }
}

const samples = [];
function plotStatus(cpu, ram) {
    samples.push([cpu, ram]);
    if (samples.length > 30) samples.shift();
    const canvas = document.getElementById('performance');
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#263544';
    for (let y = 10; y <= 150; y += 35) ctx.fillRect(0, y, canvas.width, 1);
    ['#67e8be', '#89baff'].forEach((color, index) => {
        ctx.beginPath();
        ctx.strokeStyle = ctx.fillStyle = color;
        ctx.lineWidth = 4;
        samples.forEach((sample, i) => {
            const x = 590 - 20 * (samples.length - 1 - i);
            const y = 150 - sample[index] * 1.4;
            ctx.lineTo(x, y);
            if (i === samples.length - 1) ctx.fillRect(x - 4, y - 4, 8, 8);
        });
        ctx.stroke();
    });
}

async function slideKey(key) {
    const result = document.getElementById('slideResult');
    try {
        const response = await api('/desktop/key', {key});
        result.textContent = response.status === 'success' ? 'Sent ' + key : response.message;
    } catch {
        result.textContent = 'Could not send key. Check the connection.';
    }
}

// Apply the AI & DS Lab's three consecutive detections rule to touch samples.
const pad = document.getElementById('pinchPad');
const toggle = document.getElementById('pinchEnabled');
let initialDistance = 0, streak = 0, fired = false;
function resetPinch() {
    initialDistance = streak = 0;
    fired = false;
}
toggle.onchange = () => {
    resetPinch();
    pad.classList.toggle('enabled', toggle.checked);
};
function trackPinch(event) {
    if (!toggle.checked || event.targetTouches.length !== 2 || fired) return;
    const [a, b] = event.targetTouches;
    const distance = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
    if (!initialDistance) initialDistance = distance;
    streak = initialDistance - distance >= 40 ? streak + 1 : 0;
    if (streak === 3) {
        fired = true;
        slideKey('right');
    }
}
pad.addEventListener('touchstart', trackPinch);
pad.addEventListener('touchmove', trackPinch);
pad.addEventListener('touchend', e => { if (!e.targetTouches.length) resetPinch(); });
pad.addEventListener('touchcancel', resetPinch);
