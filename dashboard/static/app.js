// AI Content Crew — Dashboard JavaScript

// Chief command interface
function runCommand(event) {
    event.preventDefault();
    const input = document.getElementById('cmdInput');
    const output = document.getElementById('cmdOutput');
    const command = input.value.trim();
    if (!command) return;

    output.textContent = '⏳ Running...';

    fetch('/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: `command=${encodeURIComponent(command)}`
    })
    .then(r => r.json())
    .then(data => {
        output.textContent = data.output || 'Done';
        input.value = '';
    })
    .catch(err => {
        output.textContent = `Error: ${err.message}`;
    });
}

// Job actions
function approveJob(jobId) {
    if (!confirm(`Approve and publish job #${jobId}?`)) return;

    fetch(`/jobs/${jobId}/approve`, { method: 'POST' })
    .then(r => r.json())
    .then(data => {
        if (data.status === 'ok') {
            showNotification('Job approved and publishing', 'success');
            setTimeout(() => location.reload(), 1000);
        } else {
            showNotification(data.message || 'Approval failed', 'error');
        }
    })
    .catch(err => showNotification(`Error: ${err.message}`, 'error'));
}

function rejectJob(jobId) {
    if (!confirm(`Reject job #${jobId} and re-queue?`)) return;

    fetch(`/jobs/${jobId}/reject`, { method: 'POST' })
    .then(r => r.json())
    .then(data => {
        showNotification('Job rejected and re-queued', 'warning');
        setTimeout(() => location.reload(), 1000);
    })
    .catch(err => showNotification(`Error: ${err.message}`, 'error'));
}

function retryJob(jobId) {
    if (!confirm(`Retry job #${jobId}?`)) return;

    fetch(`/jobs/${jobId}/retry`, { method: 'POST' })
    .then(r => r.json())
    .then(data => {
        showNotification('Job re-queued for retry', 'info');
        setTimeout(() => location.reload(), 1000);
    })
    .catch(err => showNotification(`Error: ${err.message}`, 'error'));
}

// Auto-refresh status every 30 seconds on dashboard
if (window.location.pathname === '/') {
    setInterval(() => {
        fetch('/api/status')
        .then(r => r.json())
        .then(data => {
            // Update stat cards if they exist
            const cards = document.querySelectorAll('.stat-card .stat-number');
            if (cards.length >= 5) {
                cards[0].textContent = data.jobs_total;
                cards[1].textContent = data.jobs_active;
                cards[2].textContent = data.jobs_completed;
                cards[3].textContent = data.jobs_failed;
                cards[4].textContent = `${data.avg_quality_score}/10`;
            }
        })
        .catch(() => {}); // Silently fail on network issues
    }, 30000);
}

// Simple notification system
function showNotification(message, type = 'info') {
    const notif = document.createElement('div');
    notif.style.cssText = `
        position: fixed;
        top: 20px;
        right: 20px;
        padding: 12px 20px;
        border-radius: 8px;
        font-size: 14px;
        z-index: 1000;
        animation: slideIn 0.3s ease;
        color: white;
        max-width: 400px;
    `;

    const colors = {
        success: '#22c55e',
        error: '#ef4444',
        warning: '#f59e0b',
        info: '#3b82f6'
    };
    notif.style.background = colors[type] || colors.info;
    notif.textContent = message;

    document.body.appendChild(notif);
    setTimeout(() => notif.remove(), 4000);
}

// Add slide-in animation
const style = document.createElement('style');
style.textContent = `
    @keyframes slideIn {
        from { transform: translateX(100%); opacity: 0; }
        to { transform: translateX(0); opacity: 1; }
    }
`;
document.head.appendChild(style);
