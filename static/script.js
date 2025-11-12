const wsProtocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
const ws = new WebSocket(`${wsProtocol}//${location.host}/cv/ws`);
const chat = document.getElementById('chat');
const msgInput = document.getElementById('message');
const templatesDiv = document.getElementById('templates');
const statusDiv = document.getElementById('status');
let selectedTemplate = null;
let templates = {};

// ============================================
// MUDANÇA v2.0 -> v3.0 (OpenRouter)
// Trocamos o file_id pelo texto extraído.
let cvTextContent = null; // <-- MUDANÇA
let cvFilename = null;
// ============================================

// Funções Originais Necessárias
async function loadTemplates() {
    try {
        const res = await fetch('api/templates');
        templates = await res.json();
        renderTemplates();
    } catch (err) {
        console.error('Erro ao carregar templates:', err);
    }
}

function renderTemplates() {
    templatesDiv.innerHTML = '';
    Object.entries(templates).forEach(([key, template]) => {
        const btn = document.createElement('button');
        btn.className = 'template-btn';
        btn.innerHTML = `<strong>${template.name}</strong><br><small>${template.description}</small>`;
        btn.onclick = () => selectTemplate(key, btn);
        templatesDiv.appendChild(btn);
    });
}

function selectTemplate(key, btn) {
    document.querySelectorAll('.template-btn').forEach(b => b.classList.remove('selected'));
    btn.classList.add('selected');
    selectedTemplate = key;
}

function addMsg(sender, text) {
    const msgDiv = document.createElement('div');
    msgDiv.className = `msg ${sender}`;
    const content = document.createElement('div');
    content.className = 'content';
    // Simples conversão de markdown para HTML
    text = text.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    text = text.replace(/\n/g, '<br>');
    content.innerHTML = text;
    msgDiv.appendChild(content);
    chat.appendChild(msgDiv);
    chat.scrollTop = chat.scrollHeight;
}

function sendMsg(e) {
    e.preventDefault();
    const message = msgInput.value.trim();
    if (message) {
        addMsg('user', message);
        ws.send(message);
        msgInput.value = '';
    }
}

// Eventos WebSocket
ws.onmessage = (e) => {
    try {
        const data = JSON.parse(e.data);
        addMsg(data.sender, data.text);
    } catch (err) {
        addMsg('bot', e.data); // Fallback
    }
};

ws.onopen = () => {
    loadTemplates();
    addMsg('bot', 'Olá! 👋 Sou o CareerBot (Edição OpenRouter).\nCarregue seu CV para começar a buscar vagas!');
};

// ============================================
// FUNÇÕES ATUALIZADAS (OpenRouter)
// ============================================

function togglePanel() {
    const content = document.getElementById('panel-content');
    const icon = document.getElementById('toggle-icon');
    content.classList.toggle('collapsed');
    icon.classList.toggle('collapsed');
}

async function uploadCVToContext() {
    const file = document.getElementById('cvFile').files[0];
    if (!file) {
        statusDiv.innerText = '⚠️ Por favor, selecione um arquivo de CV.';
        return;
    }

    const formData = new FormData();
    formData.append('cv_file', file);
    statusDiv.innerText = '⏳ Extraindo texto do CV no servidor...';

    try {
        const res = await fetch('upload-cv-context', { method: 'POST', body: formData });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Erro no servidor');

        // ============================================
        // MUDANÇA CRÍTICA
        cvTextContent = data.text_content; // <-- Armazena o TEXTO
        cvFilename = data.filename;
        // ============================================
        statusDiv.innerText = `✅ ${data.message}`;

        // ============================================
        // MUDANÇA CRÍTICA: Envia o texto completo para o websocket
        ws.send(JSON.stringify({
            action: 'load_cv',
            text_content: cvTextContent, // <-- Envia o TEXTO
            filename: cvFilename
        }));
        // ============================================

    } catch (err) {
        statusDiv.innerText = `❌ Erro: ${err.message}`;
    }
}

async function searchJobs() {
    const position = document.getElementById('jobPosition').value;
    const location = document.getElementById('jobLocation').value;

    if (!position) {
        alert('Por favor, digite o cargo desejado para a busca.');
        return;
    }
    statusDiv.innerText = '🔍 Buscando vagas na web...';
    addMsg('user', `Buscar vagas para ${position} em ${location || 'Brasil'}.`);

    try {
        const res = await fetch('search-jobs', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ position, location: location || 'Brasil' })
        });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.detail || data.raw_text || 'Erro na busca');

        statusDiv.innerText = `✅ Busca concluída!`;
        renderJobResults(data);

    } catch (err)
 {
        statusDiv.innerText = `❌ Erro ao buscar vagas: ${err.message}`;
        addMsg('bot', `Desculpe, ocorreu um erro ao buscar as vagas: ${err.message}`);
    }
}

async function searchJobsFromCV() {
    // ============================================
    // MUDANÇA CRÍTICA: Verifica o texto, não o ID
    if (!cvTextContent) {
        alert('Para buscar vagas com base no seu CV, primeiro carregue um CV!');
        return;
    }
    // ============================================

    statusDiv.innerText = '🤖 Analisando seu CV para encontrar as melhores vagas...';
    addMsg('user', `Buscar vagas compatíveis com meu CV.`);

    try {
        const res = await fetch('search-jobs-from-cv', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            // ============================================
            // MUDANÇA CRÍTICA: Envia o texto completo
            body: JSON.stringify({ cv_text_content: cvTextContent })
            // ============================================
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Erro na busca baseada no CV');

        const searchesText = data.searches_performed ? `${data.searches_performed} buscas realizadas.` : '';
        statusDiv.innerText = `✅ Busca concluída! ${searchesText}`;

        renderJobResults(data);

    } catch (err) {
        statusDiv.innerText = `❌ Erro na busca: ${err.message}`;
        addMsg('bot', `Desculpe, ocorreu um erro: ${err.message}`);
    }
}

async function extractCVFromImage() {
    const file = document.getElementById('cvImage').files[0];
    if (!file) {
        statusDiv.innerText = '⚠️ Por favor, selecione uma foto do seu CV.';
        return;
    }

    const formData = new FormData();
    formData.append('cv_image', file);
    statusDiv.innerText = '🖼️ Lendo a imagem do CV com IA... Isso pode levar um momento.';

    try {
        const res = await fetch('extract-cv-from-image', { method: 'POST', body: formData });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Erro no servidor');

        // ============================================
        // MUDANÇA CRÍTICA
        cvTextContent = data.text_content; // <-- Armazena o TEXTO
        cvFilename = data.filename;
        // ============================================
        statusDiv.innerText = `✅ ${data.message}`;

        // ============================================
        // MUDANÇA CRÍTICA: Envia o texto completo para o websocket
        ws.send(JSON.stringify({
            action: 'load_cv',
            text_content: cvTextContent, // <-- Envia o TEXTO
            filename: cvFilename
        }));
        // ============================================

    } catch (err) {
        statusDiv.innerText = `❌ Erro: ${err.message}`;
        addMsg('bot', `Ocorreu um erro ao processar a imagem: ${err.message}`);
    }
}


function renderJobResults(data) {
    if (data.jobs && data.jobs.length > 0) {
        let searchedForText = data.searched_for ? ` para **${data.searched_for}**` : '';
        addMsg('bot', `Encontrei ${data.jobs.length} vagas${searchedForText}! Selecione uma para análise detalhada:`);

        const jobsContainer = document.createElement('div');
        data.jobs.forEach(job => {
            const jobDiv = document.createElement('div');
            jobDiv.className = 'job-listing';

            jobDiv.innerHTML = `
                <h4>${job.title || 'Título não encontrado'}</h4>
                <p>${job.company || 'Empresa não informada'} - ${job.location || 'Local não informado'}</p>
                <button class="btn-analyze" onclick="analyzeJobUrl('${job.url}')">
                    🔬 Analisar em Detalhes
                </button>
            `;
            jobsContainer.appendChild(jobDiv);
        });
        chat.appendChild(jobsContainer);
        chat.scrollTop = chat.scrollHeight;

    } else {
        addMsg('bot', 'Não encontrei vagas com esses critérios. Tente refinar sua busca.');
    }
}

async function analyzeJobUrl(jobUrl) {
    // ============================================
    // MUDANÇA CRÍTICA: Verifica o texto, não o ID
    if (!cvTextContent) {
        alert('Para uma análise detalhada, por favor, carregue seu CV primeiro no painel acima!');
        return;
    }
    // ============================================

    if (!jobUrl || jobUrl === 'undefined' || jobUrl === 'null') {
        addMsg('bot', 'Desculpe, esta vaga não possui um link válido para análise.');
        return;
    }

    addMsg('user', `Analisar a vaga em: ${jobUrl}`);
    addMsg('bot', 'Ok! Lendo o conteúdo da página da vaga e comparando com seu CV... Isso pode demorar um pouco. ⏳');

    try {
        const res = await fetch('analyze-job-url', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            // ============================================
            // MUDANÇA CRÍTICA: Envia o texto completo
            body: JSON.stringify({
                job_url: jobUrl,
                cv_text_content: cvTextContent
            })
            // ============================================
        });

        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Erro ao analisar a vaga');

        addMsg('bot', data.analysis_report);

    } catch (err) {
        addMsg('bot', `Ocorreu um erro durante a análise: ${err.message}`);
    }
}

// Funções de template e PDF não precisam de mudanças
async function useTemplate() {
    if (!selectedTemplate) {
        statusDiv.innerText = '⚠️ Selecione um template da lista primeiro.';
        return;
    }
    statusDiv.innerText = `✅ Template '${templates[selectedTemplate].name}' selecionado.`;
    ws.send(JSON.stringify({ action: 'load_template', template_key: selectedTemplate }));
}

function exportChatToPDF() {
    const chatElement = document.getElementById('chat');
    if (chatElement.children.length === 0) {
        alert('O chat está vazio. Nada para exportar.');
        return;
    }
    const originalButtonText = document.getElementById('export-pdf-btn').innerHTML;
    document.getElementById('export-pdf-btn').innerText = 'Gerando...';
    document.getElementById('export-pdf-btn').disabled = true;
    const opt = {
        margin:       1,
        filename:     `CareerBot_Chat_${new Date().toISOString().slice(0,10)}.pdf`,
        image:        { type: 'jpeg', quality: 0.98 },
        html2canvas:  { scale: 2, useCORS: true },
        jsPDF:        { unit: 'in', format: 'a4', orientation: 'portrait' }
    };
    html2pdf().from(chatElement).set(opt).save().then(() => {
        document.getElementById('export-pdf-btn').innerHTML = originalButtonText;
        document.getElementById('export-pdf-btn').disabled = false;
    });
}