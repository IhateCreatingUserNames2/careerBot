import asyncio
import os
import io
import json
import fitz  # Biblioteca PyMuPDF
import docx  # Biblioteca python-docx
import base64
import time
import requests  # Mantido, agora é nosso cliente principal
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
# import anthropic  <-- REMOVIDO
from typing import Optional, Dict, Any

# MODIFICAÇÃO: Carregar variáveis de ambiente
load_dotenv()
app = FastAPI(title="CareerBot v2.0 - OpenRouter Edition", root_path="/cv")

# ============================================
# NOVOS MODELOS (OpenRouter)
# ============================================
# Modelos que você sugeriu e alguns adicionais
MODEL_CHAT = "openai/gpt-4o-mini"
MODEL_SEARCH = "openai/gpt-4o-mini-search-preview"  # Como solicitado
MODEL_CV_EXTRACT = "openai/gpt-oss-120b"  # Como solicitado
MODEL_JOB_ANALYSIS = "openai/gpt-4o-mini-search-preview"  # Usa busca para "ler" a URL

try:
    # Apenas a chave da OpenRouter é necessária
    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
    if not OPENROUTER_API_KEY:
        raise ValueError("Variável de ambiente OPENROUTER_API_KEY não encontrada.")
except Exception as e:
    print(f"Erro ao inicializar APIs: {e}")
    exit()

# ============================================
# TEMPLATES (Sem alterações)
# ============================================
TEMPLATES = {
    "moderno": {"name": "Moderno", "description": "Design limpo", "content": """..."""},
    "tradicional": {"name": "Tradicional", "description": "Formato clássico", "content": """..."""},
    "criativo": {"name": "Criativo", "description": "Para áreas de design", "content": """..."""},
    "conciso": {"name": "Conciso", "description": "One-page rápido", "content": """..."""}
}

# ============================================
# PROMPTS DO SISTEMA (Ajustados)
# ============================================

CV_SEARCH_TERM_EXTRACTOR = """
Você é um assistente de IA especialista em recrutamento. Sua tarefa é analisar o CV fornecido pelo usuário e extrair os termos de busca mais eficazes.

O usuário fornecerá o texto completo do CV. Analise-o.

Considere todas as experiências, habilidades e objetivos do candidato para identificar de 2 a 4 áreas de atuação distintas e relevantes. Para cada área, forneça um termo de busca conciso (2-3 palavras).

Você DEVE retornar **APENAS e SOMENTE** um objeto JSON com as seguintes chaves:
- "search_terms": Uma lista de strings, onde cada string é um cargo ou termo de busca relevante.
- "location": A cidade e estado onde o candidato reside (Se não encontrar, use "Brasil").

Exemplo de saída para um candidato com experiência em IA e Finanças:
{
  "search_terms": [
    "Arquiteto de IA",
    "Analista Financeiro Pleno",
    "Desenvolvedor Full Stack",
    "Especialista em Business Intelligence"
  ],
  "location": "Goiânia, GO"
}

Não inclua nenhuma outra palavra, explicação ou formatação. Apenas o JSON.
"""

CHAT_SYSTEM = """
Você é o "CareerBot", um assistente amigável e prático de carreira. Seu objetivo é:

1. Entender o perfil e objetivo do usuário
2. Ajudar a otimizar seu currículo para vagas específicas
3. **Buscar vagas na web compatíveis com o perfil (quando solicitado)**
4. Preparar o usuário para entrevistas
5. Manter um tom motivador e acessível

**Contexto Disponível:**
- Se o usuário carregou um CV, o texto completo estará disponível no prompt.
- Seja conciso, direto e motivador
- Sempre mencione quando detectar que há CV no contexto
- Ofereça buscar vagas compatíveis quando houver CV carregado
"""

WEB_SEARCH_SYSTEM = """
Você é um especialista em recrutamento que busca vagas na internet. Suas tarefas:
1. Buscar vagas relevantes usando suas capacidades de busca web.
2. Para cada vaga encontrada, extrair: Título da vaga, Empresa, Localização, e o Link direto (URL).
3. **RETORNAR OS RESULTADOS ESTRITAMENTE NO SEGUINTE FORMATO JSON, E NADA MAIS:**
{
  "jobs": [
    {
      "title": "...",
      "company": "...",
      "location": "...",
      "url": "..."
    }
  ]
}
Busque pelo menos 5 vagas relevantes. Se não encontrar, retorne uma lista vazia.
"""

# MODIFICADO: Este prompt não pode mais se referir a uma ferramenta 'web_fetch'.
# Ele instrui o modelo de busca a ler a URL diretamente.
JOB_ANALYSIS_SYSTEM = """
Você é um coach de carreira e especialista em recrutamento. Sua missão é realizar uma análise profunda de uma vaga específica, comparando-a com o currículo de um candidato.

O usuário fornecerá a URL da vaga e o currículo completo. Você (usando suas capacidades de busca) DEVE acessar o conteúdo da URL da vaga.

**SEU PROCESSO OBRIGATÓRIO:**
1.  **Acesse a URL da vaga** para ler seu conteúdo completo.
2.  **Analise o currículo (CV)** do usuário, também fornecido.
3.  **Crie um relatório detalhado em formato Markdown**, contendo as seguintes seções:
    -   **Análise da Vaga:** Um resumo do que a vaga pede, com base no conteúdo lido da página.
    -   **Score de Match (0-100%):** Uma estimativa de compatibilidade com uma breve justificativa.
    -   **Pontos Fortes (CV vs. Vaga):** Onde o currículo do candidato se alinha perfeitamente com os requisitos.
    -   **Gaps a Desenvolver:** Quais competências ou experiências da vaga o candidato não possui.
    -   **Sugestões para o CV:** Como reescrever 1 ou 2 pontos do currículo para destacar a aderência a esta vaga específica.
    -   **Preparação para Entrevista:** Liste 3 perguntas técnicas e 2 comportamentais prováveis, com dicas de como respondê-las.

**SE VOCÊ NÃO CONSEGUIR ACESSAR A URL:**
-   **Não invente uma análise.**
-   Responda de forma clara e amigável, informando que não foi possível acessar o conteúdo da página da vaga.
-   **Peça ao usuário para COPIAR E COLAR a descrição completa da vaga** diretamente no chat.
-   Exemplo de resposta em caso de falha: "Olá! Tentei acessar o link da vaga, mas não consegui ler o conteúdo. Isso é comum em alguns portais de emprego. Para que eu possa fazer a análise completa, você poderia, por favor, copiar toda a descrição da vaga e colar aqui no chat?"
"""

INTERVIEW_PREP_SYSTEM = """
Você é um coach de entrevistas experiente. Com base na vaga (descrição) e no CV (texto completo) do usuário, prepare-o para a entrevista:
1. Perguntas técnicas prováveis (baseadas nos requisitos da vaga).
2. Perguntas comportamentais comuns.
3. Como destacar experiências relevantes do CV.
4. Pontos fracos a trabalhar/contornar.
5. Perguntas para fazer ao entrevistador.
Seja específico e prático. Forneça exemplos de respostas.
"""

# CV_OPTIMIZER (Sem alterações, pois já esperava texto)
CV_OPTIMIZER = """
Você é um especialista em recrutamento que otimiza currículos. 
Sua tarefa:
1. Ler o currículo fornecido
2. Extrair informações principais (experiências, habilidades, formação)
3. Reescrever para destacar o que é mais relevante para a vaga/posição mencionada
4. Salvar como 'curriculo_otimizado.docx'
Seja direto e prático. O arquivo é o mais importante.
"""

# ============================================
# GERENCIAMENTO DE CONTEXTO (Modificado)
# ============================================

user_contexts = {}


class UserContext:
    def __init__(self):
        # MUDANÇA: Trocamos file_id por text_content
        self.cv_text_content: Optional[str] = None
        self.cv_filename: Optional[str] = None
        self.template_selected: Optional[str] = None
        self.jobs_found: list = []

    # MUDANÇA: O método agora armazena o texto extraído
    def set_cv(self, text_content: str, filename: str):
        self.cv_text_content = text_content
        self.cv_filename = filename

    def set_template(self, template_key: str):
        self.template_selected = template_key

    def add_jobs(self, jobs: list):
        self.jobs_found.extend(jobs)


# ============================================
# FUNÇÕES AUXILIARES (Modificado)
# ============================================

# REMOVIDO: upload_file_to_claude(..) não é mais necessário.

# ATUALIZADO: Esta é agora nossa única função de chamada de LLM
def call_openrouter(messages: list, model: str) -> str:
    """Função para chamar um modelo da OpenRouter para chat geral."""
    try:
        response = requests.post(
            url="https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": model,
                "messages": messages
            }
        )
        response.raise_for_status()
        return response.json()['choices'][0]['message']['content']
    except requests.exceptions.RequestException as e:
        print(f"Erro na API OpenRouter ({model}): {e.response.text if e.response else e}")
        return f"Desculpe, estou com um problema de conexão com a API OpenRouter ({model}). Tente novamente."


# ============================================
# ENDPOINTS (Modificados)
# ============================================

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def index():
    return FileResponse('static/index.html')


@app.get("/api/templates")
async def get_templates():
    return {key: {"name": template["name"], "description": template["description"]}
            for key, template in TEMPLATES.items()}


# MODIFICADO: Este endpoint agora extrai o texto e o retorna.
# Ele NÃO faz mais upload para uma API de arquivos.
@app.post("/upload-cv-context")
async def upload_cv_context(cv_file: UploadFile = File(...)):
    try:
        allowed_types = ["application/pdf", "text/plain",
                         "application/vnd.openxmlformats-officedocument.wordprocessingml.document"]
        if cv_file.content_type not in allowed_types:
            raise HTTPException(400, "Tipo de arquivo não suportado (apenas .pdf, .docx, .txt)")

        file_content_bytes = await cv_file.read()
        original_filename = cv_file.filename
        extracted_text = ""

        # --- Bloco de Extração de Texto ---
        if cv_file.content_type == "application/pdf":
            try:
                doc = fitz.open(stream=file_content_bytes, filetype="pdf")
                # Tenta extrair texto normal
                for page in doc:
                    extracted_text += page.get_text()

                # --- CORREÇÃO: Fallback para PDF Escaneado (Imagem) ---
                # Se extraiu menos de 50 caracteres, provavel ser imagem
                if len(extracted_text.strip()) < 50:
                    print("PDF parece ser imagem. Usando visão computacional...")
                    # Pega a primeira página como imagem
                    page = doc.load_page(0)
                    pix = page.get_pixmap()
                    img_data = pix.tobytes("png")
                    base64_image = base64.b64encode(img_data).decode('utf-8')
                    data_url = f"data:image/png;base64,{base64_image}"

                    # Chama a IA para ler a imagem
                    response = requests.post(
                        url="https://openrouter.ai/api/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "model": "google/gemini-2.5-flash-image",  # Modelo rápido de visão
                            "messages": [
                                {
                                    "role": "user",
                                    "content": [
                                        {"type": "text",
                                         "text": "Transcreva todo o texto deste documento com precisão."},
                                        {"type": "image_url", "image_url": {"url": data_url}}
                                    ]
                                }
                            ]
                        }
                    )
                    if response.status_code == 200:
                        extracted_text = response.json()['choices'][0]['message']['content']
                    else:
                        extracted_text = "Erro ao ler imagem do PDF."

                doc.close()
            except Exception as e:
                print(f"Erro PDF: {e}")
                raise HTTPException(500, f"Erro ao ler o arquivo PDF: {e}")

        elif cv_file.content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
            try:
                doc = docx.Document(io.BytesIO(file_content_bytes))
                extracted_text = "\n".join([para.text for para in doc.paragraphs])
            except Exception as e:
                raise HTTPException(500, f"Erro ao ler o arquivo DOCX: {e}")

        else:  # É text/plain
            extracted_text = file_content_bytes.decode('utf-8')

        # Verificação final de segurança
        if not extracted_text or len(extracted_text.strip()) < 10:
            return {
                "success": False,
                "text_content": "",
                "filename": original_filename,
                "message": "❌ O arquivo parece vazio ou ilegível. Tente converter para TXT."
            }

        return {
            "success": True,
            "text_content": extracted_text,
            "filename": original_filename,
            "message": f"✅ CV '{original_filename}' lido com sucesso! ({len(extracted_text)} caracteres extraídos)"
        }

    except Exception as e:
        print(f"Erro Geral Upload: {e}")
        raise HTTPException(500, str(e))


# MODIFICADO: Este endpoint agora retorna o texto extraído, não um file_id.
@app.post("/extract-cv-from-image")
async def extract_cv_from_image(cv_image: UploadFile = File(...)):
    try:
        # 1. Ler e codificar a imagem em base64
        image_bytes = await cv_image.read()
        base64_image = base64.b64encode(image_bytes).decode('utf-8')
        data_url = f"data:{cv_image.content_type};base64,{base64_image}"

        # 2. Chamar a API da OpenRouter (google/gemini-2.5-flash-image é ótimo)
        response = requests.post(
            url="https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": "google/gemini-2.5-flash-image",
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text",
                             "text": "Extraia todo o texto deste currículo de forma precisa. Retorne apenas o texto puro, sem comentários."},
                            {"type": "image_url", "image_url": {"url": data_url}}
                        ]
                    }
                ]
            }
        )
        response.raise_for_status()
        extracted_text = response.json()['choices'][0]['message']['content']

        # 3. MUDANÇA: Retornar o texto extraído, em vez de fazer upload.
        new_filename = f"{os.path.splitext(cv_image.filename)[0]}.txt"

        return {
            "success": True,
            # MUDANÇA CRÍTICA: Retornamos o texto, não um file_id
            "text_content": extracted_text,
            "filename": new_filename,
            "message": f"CV extraído de '{cv_image.filename}' e carregado!"
        }

    except requests.exceptions.RequestException as e:
        print(f"Erro na API OpenRouter: {e.response.text}")
        raise HTTPException(status_code=502, detail=f"Erro ao comunicar com a API de visão: {e.response.text}")
    except Exception as e:
        print(f"ERRO /extract-cv-from-image: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# MODIFICADO: Usa call_openrouter e o modelo de BUSCA
@app.post("/search-jobs")
async def search_jobs(data: dict):
    try:
        position = data.get("position")
        location = data.get("location", "Brasil")

        if not position:
            raise HTTPException(status_code=400, detail="Campo 'position' é obrigatório")

        search_prompt = f"Busque vagas de {position} em {location} e retorne em formato JSON, como instruído."

        messages = [
            {"role": "system", "content": WEB_SEARCH_SYSTEM},
            {"role": "user", "content": search_prompt}
        ]

        # MUDANÇA: Chamando OpenRouter com o modelo de busca
        result_text = call_openrouter(messages, MODEL_SEARCH)

        try:
            json_start = result_text.find('{')
            json_end = result_text.rfind('}') + 1
            clean_json_str = result_text[json_start:json_end]
            jobs_data = json.loads(clean_json_str)

            # MUDANÇA: Removemos a contagem de 'web_searches' específica da Claude
            return {
                "success": True,
                "jobs": jobs_data.get("jobs", [])
            }
        except (json.JSONDecodeError, IndexError) as e:
            print(f"Alerta: Modelo não retornou um JSON válido na busca. Retorno bruto: {result_text}")
            return {"success": False,
                    "raw_text": f"O assistente não conseguiu estruturar as vagas. Resposta recebida: {result_text}"}

    except Exception as e:
        print(f"ERRO EM /search-jobs: {type(e).__name__} - {e}")
        raise HTTPException(status_code=500, detail=str(e))


# MODIFICADO: Usa call_openrouter e o modelo de BUSCA
def _perform_single_search(term: str, location: str) -> list:
    """Função auxiliar para realizar uma única busca de vaga e tratar erros."""
    try:
        search_prompt = f"Busque vagas para '{term}' em '{location} ou Remoto' e retorne em formato JSON, como instruído."

        messages = [
            {"role": "system", "content": WEB_SEARCH_SYSTEM},
            {"role": "user", "content": search_prompt}
        ]

        # MUDANÇA: Chamando OpenRouter com o modelo de busca
        result_text = call_openrouter(messages, MODEL_SEARCH)

        json_start = result_text.find('{')
        json_end = result_text.rfind('}') + 1
        if json_start == -1:
            return []

        clean_json_str = result_text[json_start:json_end]
        jobs_data = json.loads(clean_json_str)
        return jobs_data.get("jobs", [])
    except Exception as e:
        print(f"Alerta: Falha na busca individual por '{term}'. Erro: {e}")
        return []


# MODIFICADO: Endpoint agora recebe 'cv_text_content' em vez de 'cv_file_id'
@app.post("/search-jobs-from-cv")
def search_jobs_from_cv(data: dict):
    try:
        # MUDANÇA CRÍTICA: Recebemos o texto do CV, não um ID.
        cv_text = data.get("cv_text_content")
        if not cv_text:
            raise HTTPException(400, "Texto do CV é obrigatório.")

        # Passo 1: Extrair termos de busca (agora usando OpenRouter)

        # O prompt do sistema espera o CV, então o passamos no prompt do usuário
        user_prompt_extract = f"**Currículo para Análise:**\n{cv_text}\n\n**Minha Tarefa:**\nExtraia os termos de busca e localização deste CV, conforme as instruções do sistema."

        messages_extract = [
            {"role": "system", "content": CV_SEARCH_TERM_EXTRACTOR},
            {"role": "user", "content": user_prompt_extract}
        ]

        # MUDANÇA: Usando o modelo de extração (gpt-oss-120b)
        extracted_text = call_openrouter(messages_extract, MODEL_CV_EXTRACT)

        try:
            json_start = extracted_text.find('{')
            json_end = extracted_text.rfind('}') + 1
            clean_json_str = extracted_text[json_start:json_end]
            keywords = json.loads(clean_json_str)
        except json.JSONDecodeError:
            raise HTTPException(400,
                                f"Não foi possível extrair os termos de busca do CV. O assistente respondeu: {extracted_text}")

        search_terms_list = keywords.get("search_terms", [])
        location = keywords.get("location") or "Brasil"

        if not search_terms_list:
            raise HTTPException(400, "Não foi possível extrair os termos de busca do CV.")

        # Passo 2: Buscar vagas (lógica síncrona mantida, está correta)
        all_jobs = []
        seen_urls = set()

        for term in search_terms_list:
            job_list = _perform_single_search(term, location)
            for job in job_list:
                job_url = job.get("url")
                if job_url and job_url not in seen_urls:
                    all_jobs.append(job)
                    seen_urls.add(job_url)
            time.sleep(1)

        return {
            "success": True,
            "jobs": all_jobs,
            "searched_for": f"{', '.join(search_terms_list)} em {location} (e remoto)",
            "searches_performed": len(search_terms_list)
        }

    except HTTPException as e:
        raise e
    except Exception as e:
        print(f"ERRO CRÍTICO /search-jobs-from-cv: {e}")
        raise HTTPException(500, str(e))


# MODIFICADO: Remove 'web_fetch' e usa modelo de busca para ler a URL.
# Também recebe 'cv_text_content'.
@app.post("/analyze-job-url")
async def analyze_job_url(data: dict):
    try:
        job_url = data.get("job_url")
        # MUDANÇA CRÍTICA: Recebe o texto do CV
        cv_text = data.get("cv_text_content")

        if not job_url or not cv_text:
            raise HTTPException(status_code=400, detail="URL da vaga e Texto do CV são obrigatórios.")

        # MUDANÇA: O prompt do usuário agora contém TUDO.
        analysis_prompt = f"""
        Por favor, acesse e analise o conteúdo da vaga na seguinte URL: {job_url}

        Depois, compare o conteúdo desta vaga com o currículo do candidato, que forneço abaixo.

        **Currículo do Candidato:**
        {cv_text}

        **Sua Tarefa:**
        Siga as instruções do sistema para gerar o relatório de análise detalhado.
        """

        messages = [
            {"role": "system", "content": JOB_ANALYSIS_SYSTEM},
            {"role": "user", "content": analysis_prompt}
        ]

        # MUDANÇA: Usando o modelo de análise/busca
        analysis_report = call_openrouter(messages, MODEL_JOB_ANALYSIS)

        return {"success": True, "analysis_report": analysis_report}

    except Exception as e:
        print(f"ERRO EM /analyze-job-url: {type(e).__name__} - {e}")
        raise HTTPException(status_code=500, detail=str(e))


# MODIFICADO: Recebe 'cv_text_content'
@app.post("/prepare-interview")
async def prepare_interview(data: dict):
    try:
        job_desc = data.get("job_description")
        # MUDANÇA CRÍTICA: Recebe o texto do CV
        cv_text = data.get("cv_text_content")

        if not job_desc or not cv_text:
            raise HTTPException(status_code=400, detail="'job_description' e 'cv_text_content' são obrigatórios")

        # MUDANÇA: O prompt do usuário agora contém TUDO.
        prompt = f"""
        **Descrição da Vaga:**
        {job_desc}

        **Currículo do Candidato:**
        {cv_text}

        **Minha Tarefa:**
        Analise o CV fornecido e a Vaga, e prepare o candidato para a entrevista.
        """

        messages = [
            {"role": "system", "content": INTERVIEW_PREP_SYSTEM},
            {"role": "user", "content": prompt}
        ]

        # MUDANÇA: Usando o modelo de chat (ou o MODEL_CV_EXTRACT se preferir mais potência)
        prep_guide = call_openrouter(messages, MODEL_CHAT)

        return {"success": True, "preparation_guide": prep_guide}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# MODIFICADO: WebSocket agora armazena 'cv_text_content'
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    session_id, history = str(id(websocket)), []
    user_contexts[session_id] = UserContext()
    context = user_contexts[session_id]
    try:
        while True:
            message = await websocket.receive_text()
            try:
                cmd = json.loads(message)
                # MUDANÇA: Ação 'load_cv' agora recebe 'text_content'
                if cmd.get("action") == "load_cv":
                    context.set_cv(cmd["text_content"], cmd["filename"])
                    await websocket.send_json(
                        {"sender": "bot", "text": f"✅ CV '{cmd['filename']}' (texto extraído) carregado no contexto!"})
                    continue
            except json.JSONDecodeError:
                pass

            history.append({"role": "user", "content": message})

            # Prepara a chamada da API para OpenRouter
            messages_for_api = [{"role": "system", "content": CHAT_SYSTEM}]

            # MUDANÇA: Injeta o TEXTO do CV na conversa, se existir.
            # Isso replica a lógica anterior de 'file_id'
            chat_history = list(history)  # Copia o histórico

            if context.cv_text_content:
                # Se temos CV, modificamos a última mensagem do usuário para incluir o contexto
                last_user_message = chat_history.pop()  # Tira o {"role": "user", "content": message}

                # Adiciona o histórico anterior (sem a última msg)
                messages_for_api.extend(chat_history)

                # Cria a nova mensagem de usuário com contexto
                new_content = f"**Contexto (Meu CV '{context.cv_filename}'):**\n{context.cv_text_content}\n\n**Minha Mensagem:**\n{message}"
                messages_for_api.append({"role": "user", "content": new_content})

                # Atualiza o histórico local para a próxima vez
                history.pop()  # Remove o 'message' simples
                history.append({"role": "user", "content": new_content})  # Adiciona o com contexto
            else:
                # Sem CV, apenas usa o histórico
                messages_for_api.extend(chat_history)

            # MUDANÇA: Chamada única para call_openrouter
            bot_text = call_openrouter(messages_for_api, MODEL_CHAT)

            history.append({"role": "assistant", "content": bot_text})
            await websocket.send_json({"sender": "bot", "text": bot_text})

    except WebSocketDisconnect:
        if session_id in user_contexts: del user_contexts[session_id]


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8032, reload=True)