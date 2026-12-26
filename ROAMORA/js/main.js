// Shared Bootstrap-based interactions for Roamora.
document.addEventListener('DOMContentLoaded', () => {
  const islandNames = ['redang', 'perhentian', 'tioman', 'kapas', 'pangkor', 'mabul'];
  document.querySelectorAll('.year').forEach(el => el.textContent = new Date().getFullYear());

  // Compatibility with the starter project's old island.html?name=... URLs.
  if (location.pathname.endsWith('/island.html')) {
    const name = new URLSearchParams(location.search).get('name')?.toLowerCase();
    if (islandNames.includes(name)) location.replace(name + '/index.html');
    else location.replace('explore.html');
    return;
  }

  // Explore: name/full name/state search + state filter.
  const search = document.getElementById('island-search');
  const filter = document.getElementById('state-filter');
  if (search && filter) {
    const cards = [...document.querySelectorAll('.searchable')];
    const count = document.getElementById('result-count');
    const empty = document.getElementById('no-results');
    const update = () => {
      const q = search.value.trim().toLowerCase().replace(/\s+/g, ' ');
      const state = filter.value.toLowerCase();
      let visible = 0;
      cards.forEach(card => {
        const haystack = card.dataset.name + ' ' + card.dataset.state;
        const matches = q.split(' ').every(term => haystack.includes(term)) &&
          (!state || card.dataset.state === state);
        card.hidden = !matches;
        if (matches) visible++;
      });
      count.textContent = visible + ' island' + (visible === 1 ? '' : 's') + ' found';
      empty.hidden = visible !== 0;
    };
    search.addEventListener('input', update);
    filter.addEventListener('change', update);
    document.getElementById('clear-filter').addEventListener('click', () => {
      search.value = ''; filter.value = ''; update(); search.focus();
    });
    update();
  }
  const form = document.getElementById('contact-form');
  if (!form) return;
  const island = new URLSearchParams(location.search).get('island');
  if (islandNames.includes(island)) form.elements.island.value = island;
  const feedback = document.getElementById('form-feedback');
  const submit = document.getElementById('send-message');
  const setStatus = (message, type = '') => {
    feedback.textContent = message;
    feedback.className = 'form-feedback mb-0 mt-3 ' + type;
  };
  // A static preview cannot send to SMTP. Do not claim that a message was delivered.
  if (location.protocol === 'file:') {
    setStatus('To send email, open the site using the configured Roamora server.', 'error');
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!form.reportValidity() || submit.disabled) return;
    if (location.protocol === 'file:') {
      setStatus('Email cannot be sent from a local HTML file. Start the Roamora server first.', 'error');
      return;
    }
    submit.disabled = true;
    submit.textContent = 'Sending…';
    setStatus('Sending your enquiry…');
    try {
      const payload = Object.fromEntries(new FormData(form).entries());
      const response = await fetch(form.action, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
      });
      if (!response.headers.get('content-type')?.includes('application/json')) {
        throw new Error('Email server is not connected. Please run the Roamora server and configure email.');
      }
      const result = await response.json();
      if (response.ok && result.admin_sent && result.sender_sent) {
        setStatus(result.message + ' Check the inbox for ' + payload.email + ' (including Spam/Junk).', 'success');
        form.reset();
      } else if (result.admin_sent) {
        setStatus(result.message, 'error');
        form.reset(); // Avoid accidentally sending a duplicate to admin.
      } else {
        setStatus(result.message || 'Unable to send your message. Please try again later.', 'error');
      }
    } catch (error) {
      setStatus('Could not confirm delivery. ' + (error.message || 'Check the email server.'), 'error');
    } finally {
      submit.disabled = false;
      submit.textContent = 'Send message →';
    }
  });
});
