let mediaRecorder = null;
let recordedChunks = [];
let recordingUrl = null;
let recordingStartedAt = 0;
const uploadedThumbnails = [];
let pendingImages = [];
let isSending = false;
let cvPhotoDataUrl = null;
let cvDataJson = null;

function readFileAsDataURL(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(file);
    });
}

function beginLocalRecording(stream) {
    recordedChunks = [];

    const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : '';

    const recorder = new MediaRecorder(
        stream,
        mimeType ? { mimeType } : {}
    );

    mediaRecorder = recorder;
    console.log('Формат:', recorder.mimeType);

    recorder.onstart = () => {
        recordingStartedAt = performance.now();
        console.log('✅ Записът започна!');
    };

    recorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
            recordedChunks.push(event.data);
        }
    };

    recorder.onerror = (event) => {
        console.error('❌ Грешка при запис:', event.error);
    };

    recorder.onstop = () => {
        const blob = new Blob(recordedChunks, {
            type: recorder.mimeType
        });

        if (blob.size === 0) {
            console.error('❌ Аудиофайлът е празен!');
            return;
        }

        if (recordingUrl) {
            URL.revokeObjectURL(recordingUrl);
        }

        recordingUrl = URL.createObjectURL(blob);
        const audio = document.getElementById('recordingPlayback');

        if (audio) {
            audio.onerror = () => {
                console.error('❌ Грешка при възпроизвеждане:', audio.error);
            };

            audio.onloadedmetadata = () => {
                console.log('✅ Аудиото е заредено, продължителност:', audio.duration);
            };

            audio.src = recordingUrl;
            audio.load();
        }
    };

    recorder.start(1000);
}

function endLocalRecording() {
    if (!mediaRecorder) return;

    if (mediaRecorder.state === 'recording') {
        mediaRecorder.stop();
    }
}

(() => {
    const root = document;

    let socket, context, stream, source, processor, player, expectAudio = false;
    let latestCvData = {};

    const log = root.querySelector('#log'),
        state = root.querySelector('#status'),
        start = root.querySelector('#startBtn'),
        stop = root.querySelector('#stopBtn'),
        downloadBtn = root.querySelector('#downloadBtn'),
        addCvPhotoBtn = root.querySelector('#addCvPhotoBtn'),
        cvPhotoInput = root.querySelector('#cvPhotoInput'),
        clearBtn = root.querySelector('#clearBtn'),
        imageBtn = root.querySelector('#imageBtn'),
        imageInput = root.querySelector('#imageInput'),
        cameraBtn = root.querySelector('#cameraBtn'),
        cameraInput = root.querySelector('#cameraInput'),
        transcript = root.querySelector('#transcript'),
        cvOutput = root.querySelector('#cvOutput'),
        cvLegacy = root.querySelector('#cv');
        const textInput = document.getElementById('textInput');
        const sendBtn = document.getElementById('sendBtn');

    function note(s) {
        if (!log) return;
        log.textContent = (new Date().toLocaleTimeString() + ' ' + s + '\n' + log.textContent).slice(0, 4000);
    }

    function setState(s) {
        if (!state) return;
        state.textContent = 'Статус: ' + s;
    }

    function appendMessage(sender, text, isHtml = false) {
        const messagesBox = document.getElementById('transcript');
        if (!messagesBox) return;

        const div = document.createElement('div');
        div.className = `msg ${sender}`;

        if (isHtml) {
            div.innerHTML = text;
        } else {
            div.textContent = text;
        }

        messagesBox.appendChild(div);
        messagesBox.scrollTop = messagesBox.scrollHeight;

        return div;
    }

    function updateCvDisplay(data) {
        latestCvData = data || {};
        const cvDataJson = JSON.stringify(latestCvData, null, 2);
        if (cvOutput) cvOutput.textContent = cvDataJson;
        if (cvLegacy) cvLegacy.textContent = cvDataJson;
        if (downloadBtn) {
            downloadBtn.disabled = Object.keys(latestCvData).length === 0;
        }
    }

    function silencePlayback() {
        if (player) {
            player.pause();
            player.removeAttribute("src");
            player.load();
        }
    }

    function downsample(input, rate) {
        if (rate === 16000) {
            return input;
        }

        let step = rate / 16000, n = Math.floor(input.length / step), out = new Float32Array(n);
        for (let i = 0; i < n; i++) {
            let a = Math.floor(i * step), b = Math.max(a + 1, Math.floor((i + 1) * step));
            let sum = 0;
            for (let k = a; k < Math.min(b, input.length); k++) sum += input[k];
            out[i] = sum / Math.min(b - a, input.length - a);
        }
        return out;
    }

    function openSocket() {
        if (socket && socket.readyState === WebSocket.OPEN) {
            return Promise.resolve();
        }

        return new Promise((resolve, reject) => {
            const conversationId = getOrCreateConversationId();
            const wsProtocol = window.location.protocol === 'https:' ? 'wss://' : 'ws://';
            const modeEl = document.getElementById("modeSelect");
            const selectedMode = (modeEl && modeEl.value) ? modeEl.value : (localStorage.getItem("currentMode") || 'assistant');

            socket = new WebSocket(`${wsProtocol}${location.host}/ws/voice?mode=${selectedMode}&cid=${encodeURIComponent(conversationId)}`);
            socket.binaryType = 'blob';

            socket.onopen = () => {
                note('Връзката със сървъра е установена.');
                resolve();
            };

            socket.onmessage = async e => {
                if (e.data instanceof Blob) {
                    if (expectAudio) {
                        expectAudio = false;
                        silencePlayback();
                        const mp3Blob = new Blob([e.data], { type: 'audio/mpeg' });
                        const url = URL.createObjectURL(mp3Blob);
                        player = new Audio(url);
                        player.onended = () => URL.revokeObjectURL(url);
                        try {
                            await player.play();
                        } catch (err) {
                            note('Кликни в страницата за звук: ' + err.message);
                        }
                    }
                    return;
                }

                const m = JSON.parse(e.data);
                switch (m.type) {
                    case 'state':
                    case 'cv':
                        updateCvDisplay(m.data);
                        if (m.answer) {
                            appendMessage('assistant', m.answer);
                            note('Асистент: ' + m.answer);
                        }
                        break;
                    case 'transcript':
                        appendMessage('user', m.text);
                        note('Разпознато: ' + m.text);
                        break;
                    case 'audio':
                        expectAudio = true;
                        break;
                    case 'speech_start':
                        silencePlayback();
                        break;
                    case 'processing':
                        setState('Обработвам...');
                        break;
                    case 'metrics':
                        note('STT ' + m.stt_ms + ' ms / LLM ' + m.llm_ms + ' ms / TTS ' + m.tts_ms + ' ms');
                        setState(stream ? 'Слушам' : 'В готовност');
                        break;
                    case 'error':
                        note('Грешка: ' + m.message);
                        setState('Грешка');
                        break;
                }
            };

            socket.onerror = (err) => {
                note('WebSocket проблем');
                reject(err);
            };

            socket.onclose = () => {
                socket = null;
                setState('В готовност');
            };
        });
    }

    let connecting = null;
    function ensureSocketConnected() {
        connecting ||= openSocket().finally(() => { connecting = null; });
        return connecting;
    }

    async function begin() {
        start.disabled = true;
        try {
            stream = await navigator.mediaDevices.getUserMedia({
                audio: {
                    echoCancellation: true,
                    noiseSuppression: true,
                    autoGainControl: true
                }
            });

            beginLocalRecording(stream);
            context = new AudioContext();
            source = context.createMediaStreamSource(stream);
            processor = context.createScriptProcessor(4096, 1, 1);

            processor.onaudioprocess = e => {
                if (!socket || socket.readyState !== 1) return;

                const pcm = downsample(e.inputBuffer.getChannelData(0), context.sampleRate);
                const out = new Int16Array(pcm.length);
                for (let i = 0; i < out.length; i++) {
                    out[i] = Math.max(-32768, Math.min(32767, Math.round(pcm[i] * 32767)));
                }
                socket.send(out.buffer);
            };

            source.connect(processor);
            processor.connect(context.destination);

            await ensureSocketConnected();
            stop.disabled = false;
            setState('Слушам (16 kHz PCM)');
        } catch (e) {
            note('Старт неуспешен: ' + e.message);
            end();
        }
    }

    async function loadHistory() {
        const conversationId = getOrCreateConversationId();

        try {
            const response = await fetch(
                `/api/history/${encodeURIComponent(conversationId)}`
            );

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const data = await response.json();

            console.log(data);
            console.log(data.turns);

            renderHistory(data.turns || []);
        } catch (error) {
            console.error("Грешка при зареждане на историята:", error);
        }
    }

    // TODO Move all eventListeners on one place !!!
    document.addEventListener("DOMContentLoaded", async () => {
        await loadHistory();

        await ensureSocketConnected();
    });

    function renderHistory(turns) {
        console.log(turns);
        const currentConversationId = getOrCreateConversationId();
        const messagesBox = document.getElementById('transcript') || transcript;

        if (!Array.isArray(turns) || turns.length === 0) return;
        const key = `img_thumbs_${currentConversationId}`;
        const savedThumbs = JSON.parse(localStorage.getItem(key) || '[]');
        let thumbIndex = 0;
        turns.forEach((turn) => {
            if (turn.user_text?.startsWith('data:image/')) {
                const parts = turn.user_text.split('|||');
                const thumbs = parts.filter(p => p.startsWith('data:image/'));
                const caption = parts.filter(p => !p.startsWith('data:image/')).join('|||');
                renderUserMessage(thumbs, caption);
            } else if (turn.user_text) {
                appendMessage('user', turn.user_text);
            }

            if (turn.assistant_text) {
                appendMessage("assistant", turn.assistant_text);
            }
        });
    }

    function end() {
        endLocalRecording();
        silencePlayback();

        if (processor) {
            processor.disconnect();
            processor.onaudioprocess = null;
            processor = null;
        }
        if (source) {
            source.disconnect();
            source = null;
        }
        if (stream) {
            stream.getTracks().forEach(t => t.stop());
            stream = null;
        }
        if (context) {
            context.close();
            context = null;
        }
        if (socket) {
            const ws = socket;
            socket = null;
            if (ws.readyState < 2) ws.close();
        }

        start.disabled = false;
        stop.disabled = true;
        setState('Изключено');
    }

    function downloadCv() {
//        const blob = new Blob([JSON.stringify(latestCvData, null, 2)], { type: 'application/json' });
        downloadCvPdf(latestCvData);
//        const url = URL.createObjectURL(blob);
////        console.log(cvDataJson);
////        console.log(latestCvData);
//        const a = document.createElement('a');
//        a.href = url;
//        a.download = 'cv_data.json';
//        document.body.appendChild(a);
//        a.click();
//        a.remove();
//        URL.revokeObjectURL(url);
    }

    function setVisionLoading(isLoading, customText = "") {
        const statusEl = document.getElementById("visionStatus");
        const textEl = document.getElementById("visionStatusText");
        const imageBtn = document.getElementById("imageBtn");

        if (statusEl) {
            statusEl.style.display = isLoading ? "flex" : "none";
            if (customText && textEl) textEl.textContent = customText;
        }
        if (imageBtn) {
            imageBtn.disabled = isLoading;
        }
    }

    function clearAll() {
        if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: 'reset' }));
        }
        if (transcript) {
            transcript.innerHTML = '';
        }
        if (log) {
            log.textContent = '';
        }

        cvPhotoDataUrl = null;
        if (addCvPhotoBtn) {
            addCvPhotoBtn.textContent = '🖼️ Добави Снимка към CV';
        }

        if (cvPhotoInput) {
            cvPhotoInput.value = '';
        }

        const currentConversationId = getOrCreateConversationId();
        localStorage.removeItem(`img_thumbs_${currentConversationId}`);
        updateCvDisplay({});
        note('Интерфейсът е изчистен.');
    }

    async function handleImageUpload(files, question, thumbs) {
        setVisionLoading(true, 'Анализирам изображенията...');
        setState('Анализирам снимките...');
        try {
            const descriptions = [];
            for (let i = 0; i < files.length; i++) {
                const formData = new FormData();
                formData.append('image', files[i]);   // prompt-ът е OCR default-ът на сървъра

                const response = await fetch('/analyze-image', { method: 'POST', body: formData });
                if (!response.ok) {
                    const err = await response.json().catch(() => ({}));
                    throw new Error(err.detail || `HTTP ${response.status}`);
                }
                const text = ((await response.json()).description || '').trim();
                if (text) descriptions.push(`[Снимка ${i + 1}]: ${text}`);
            }
            if (!descriptions.length) throw new Error('Празен резултат от анализа');

            await ensureSocketConnected();
            socket.send(JSON.stringify({
                type: 'image_context',
                description: descriptions.join('\n\n'),
                thumbnail: thumbs.join('|||'),
                question
            }));
            setState('Обработвам...');
            return true;
        } catch (error) {
            console.error(error);
            note('Грешка: ' + error.message);
            setState('Грешка');
            return false;
        } finally {
            setVisionLoading(false);
        }
    }

    function renderUserMessage(thumbs, text) {
        const message = appendMessage('user', '');
        for (const src of thumbs) {
            const img = document.createElement('img');
            img.src = src;
            img.alt = 'Прикачено изображение';
            img.className = 'chat-image';
            message.appendChild(img);
        }
        if (text) {
            const p = document.createElement('p');
            p.textContent = text;
            message.appendChild(p);
        }
    }

    start.addEventListener('click', begin);
    stop.addEventListener('click', end);
    if (downloadBtn) {
        downloadBtn.addEventListener('click', downloadCv);
    }
    if (clearBtn) {
        clearBtn.addEventListener('click', clearAll);
    }

    document.addEventListener("DOMContentLoaded", () => {
        const modeSelect = document.getElementById("modeSelect");
        if (modeSelect) {
            modeSelect.addEventListener("change", (event) => {
                changeMode(event.target.value);
            });
        }

        if (typeof ensureSocketConnected === "function") {
            ensureSocketConnected();
        }
    });

    function changeMode(value) {
        if (socket) {
            socket.onclose = null;   // старият socket да не нулира новия
            socket.close();
            socket = null;
        }
        connecting = null;
        ensureSocketConnected();
    }

    function getOrCreateConversationId() {
        let cid = localStorage.getItem("voice_ai_cid");
        if (!cid) {
            cid = (crypto.randomUUID)
                ? crypto.randomUUID()
                : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
                    const r = (Math.random() * 16) | 0;
                    return (c === "x" ? r : (r & 0x3) | 0x8).toString(16);
                });
            localStorage.setItem("voice_ai_cid", cid);
        }
        return cid;
    }

    // 1. Автоматичен избор на поддържан аудио формат (Chrome/Android -> webm, iPhone/Safari -> mp4)
    function getSupportedMimeType() {
        const types = [
            "audio/webm;codecs=opus",
            "audio/webm",
            "audio/mp4",
            "audio/ogg;codecs=opus",
        ];
        for (const type of types) {
            if (window.MediaRecorder && MediaRecorder.isTypeSupported(type)) {
                return type;
            }
        }
        return ""; // Браузърът сам избира формата по подразбиране
    }

    // 2. Отключване на аудио плейъра на телефон при първо докосване
    let audioUnlocked = false;
    function unlockMobileAudio(playerElement) {
        if (audioUnlocked || !playerElement) return;
        // Тих 1-секунден WAV за отключване на autoplay на iOS/Android
        playerElement.src = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";
        playerElement.play()
            .then(() => {
                playerElement.pause();
                playerElement.removeAttribute("src");
                audioUnlocked = true;
            })
            .catch(() => {});
    }

    // 3. Универсално закачане на бутона за запис (работи и с мишка, и с пръст на телефон)
    const recordBtn = document.getElementById("startBtn"); // или ID-то на вашия бутон
    const audioPlayer = document.getElementById("player");  // или ID-то на вашия <audio> елемент

    if (recordBtn) {
        recordBtn.addEventListener("pointerdown", async (e) => {
            e.preventDefault();
            recordBtn.setPointerCapture(e.pointerId); // Държи записа активен дори пръстът да се мръдне леко
            unlockMobileAudio(audioPlayer);

            // Извикайте вашата функция за старт на записа, напр. startRecording();
            await startMobileSafeRecording();
        });

        const stopHandler = (e) => {
            if (recordBtn.hasPointerCapture(e.pointerId)) {
                recordBtn.releasePointerCapture(e.pointerId);
            }
            // Извикайте вашата функция за спиране на записа, напр. stopRecording();
            if (typeof stopRecording === "function") {
                stopRecording();
            }
        };

        recordBtn.addEventListener("pointerup", stopHandler);
        recordBtn.addEventListener("pointercancel", stopHandler);
    }

    // 4. Безопасно стартиране на MediaRecorder за телефон и десктоп
    let mediaRecorder = null;
    let audioChunks = [];

    async function startMobileSafeRecording() {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            const mimeType = getSupportedMimeType();
            mediaRecorder = mimeType
                ? new MediaRecorder(stream, { mimeType })
                : new MediaRecorder(stream);

            audioChunks = [];
            mediaRecorder.ondataavailable = (event) => {
                if (event.data && event.data.size > 0) {
                    audioChunks.push(event.data);
                }
            };

            mediaRecorder.onstop = () => {
                const blobType = mimeType || mediaRecorder.mimeType || "audio/webm";
                const audioBlob = new Blob(audioChunks, { type: blobType });

                // Изпращане по вашия WebSocket
                if (typeof ws !== "undefined" && ws && ws.readyState === WebSocket.OPEN) {
                    ws.send(audioBlob);
                }
                stream.getTracks().forEach((track) => track.stop());
            };

            mediaRecorder.start();
        } catch (err) {
            console.error("Грешка с микрофона на устройството:", err);
            alert("Няма достъп до микрофона. Проверете дали сайтът е отворен през HTTPS.");
        }
    }

    function saveImageThumb(convId, dataUrl) {
        if (!convId || !dataUrl) return;
        const key = `img_thumbs_${convId}`;
        const list = JSON.parse(localStorage.getItem(key) || '[]');
        list.push(dataUrl);
        try {
            localStorage.setItem(key, JSON.stringify(list));
        } catch (e) {
            console.warn('localStorage is full, clearing old miniatures:', e);
            localStorage.removeItem(key);
        }
    }

    function createLightThumbnail(file, maxWidth = 240) {
        return new Promise((resolve) => {
            const reader = new FileReader();
            reader.onload = (e) => {
                const img = new Image();
                img.onload = () => {
                    const scale = Math.min(1, maxWidth / img.width);
                    const canvas = document.createElement('canvas');
                    canvas.width = Math.round(img.width * scale);
                    canvas.height = Math.round(img.height * scale);
                    const ctx = canvas.getContext('2d');
                    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
                    resolve(canvas.toDataURL('image/jpeg', 0.75));
                };
                img.src = e.target.result;
            };
            reader.readAsDataURL(file);
        });
    }

    function renderPendingImages() {
        const box = document.getElementById('pendingAttachments');
        if (!box) return;

        box.innerHTML = '';
        box.style.display = pendingImages.length ? 'flex' : 'none';

        pendingImages.forEach((file, index) => {
            const wrapper = document.createElement('div');
            wrapper.className = 'pending-thumb';

            const img = document.createElement('img');
            const url = URL.createObjectURL(file);

            img.src = url;
            img.alt = file.name || 'Изображение';

            img.onload = () => URL.revokeObjectURL(url);
            img.onerror = () => URL.revokeObjectURL(url);

            const removeBtn = document.createElement('button');
            removeBtn.type = 'button';
            removeBtn.className = 'remove-btn';
            removeBtn.textContent = '×';

            removeBtn.addEventListener('click', () => {
                pendingImages.splice(index, 1);
                renderPendingImages();
            });

            wrapper.appendChild(img);
            wrapper.appendChild(removeBtn);
            box.appendChild(wrapper);
        });
    }

    function addPendingImages(files) {
        const list = Array.from(files || []);

        const valid = list.filter(file =>
            file instanceof File &&
            file.type.startsWith('image/')
        );

        if (!valid.length) return;

        pendingImages.push(...valid);
        renderPendingImages();
        textInput.focus();
    }

    // Поставяне на изображение с Ctrl+V
    textInput.addEventListener('paste', event => {
        const files = [];

        for (const item of event.clipboardData?.items || []) {
            if (item.kind === 'file' &&
                item.type.startsWith('image/')) {

                const file = item.getAsFile();

                if (file) files.push(file);
            }
        }

        if (files.length) {
            event.preventDefault();
            addPendingImages(files);
        }
    });

    // Избор от бутона за изображения
    imageBtn.addEventListener('click', () => {
        imageInput.click();
    });

    imageInput.addEventListener('change', event => {
        addPendingImages(event.target.files);
        event.target.value = '';
    });

    // Избор от камера
    if (cameraBtn && cameraInput) {
        cameraBtn.addEventListener('click', () => {
            cameraInput.click();
        });

        cameraInput.addEventListener('change', event => {
            addPendingImages(event.target.files);
            event.target.value = '';
        });
    }

    async function sendMessage() {
        if (isSending) return;

        const text = textInput.value.trim();
        const files = [...pendingImages];

        if (!text && files.length === 0) return;

        isSending = true;
        sendBtn.disabled = true;

        try {
            if (files.length > 0) {
                const thumbs = await Promise.all(files.map(f => createLightThumbnail(f)));
                if (!await handleImageUpload(files, text, thumbs)) return;

                renderUserMessage(thumbs, text);
                pendingImages = pendingImages.filter(f => !files.includes(f));
                renderPendingImages();
                textInput.value = '';
            } else {
                await ensureSocketConnected();

                if (!socket || socket.readyState !== WebSocket.OPEN) {
                    throw new Error('Няма WebSocket връзка');
                }

                socket.send(JSON.stringify({
                    type: 'text_message',
                    text: text
                }));

                appendMessage('user', text);
                textInput.value = '';
                setState('Обработвам...');
            }

        } catch (error) {
            console.error(error);
            note('Грешка при изпращане: ' + error.message);

        } finally {
            isSending = false;
            sendBtn.disabled = false;
        }
    }

    sendBtn.addEventListener('click', sendMessage);

    textInput.addEventListener('keydown', event => {
        if (event.key === 'Enter' &&
            !event.shiftKey &&
            !event.isComposing) {

            event.preventDefault();
            sendMessage();
        }
    });

    addCvPhotoBtn.addEventListener('click', (event) => {

    });

    if (addCvPhotoBtn && cvPhotoInput) {
        addCvPhotoBtn.addEventListener('click', () => cvPhotoInput.click());

        cvPhotoInput.addEventListener('change', (e) => {
            const file = e.target.files?.[0];
            if (!file) return;

            const reader = new FileReader();
            reader.onload = () => {
                cvPhotoDataUrl = reader.result;
                addCvPhotoBtn.textContent = '✅ Снимка добавена';
                addCvPhotoBtn.title = file.name;
            };
            reader.readAsDataURL(file);
        });
    }

    function escapeHtml(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function downloadCvPdf(rawCv) {
        const cvData = (rawCv && rawCv.data && typeof rawCv.data === 'object' && !Array.isArray(rawCv.data))
            ? rawCv.data
            : rawCv;

        if (!cvData || typeof cvData !== 'object' || Object.keys(cvData).length === 0) {
            alert('Няма попълнени CV данни за генериране на PDF.');
            return;
        }

        const fullName = escapeHtml(cvData.full_name || 'Автобиография (CV)');
        const title = escapeHtml(cvData.title || '');
        const contacts = [cvData.email, cvData.phone, cvData.location]
            .filter(Boolean)
            .map(escapeHtml)
            .join(' &nbsp;•&nbsp; ');

        const formatClickableLink = (rawUrl) => {
            const clean = String(rawUrl).trim();
            const fullHref = /^https?:\/\//i.test(clean) ? clean : `https://${clean}`;
            return `<a href="${escapeHtml(fullHref)}" style="color:#2563eb; text-decoration:none;">${escapeHtml(clean)}</a>`;
        };

        const links = [cvData.github, cvData.linkedin]
            .filter(Boolean)
            .map(formatClickableLink)
            .join(' &nbsp;•&nbsp; ');

        const expYears = cvData.years_of_experience;
        const expBadge = (expYears !== null && expYears !== undefined && expYears !== '')
            ? `<div style="display:inline-block; background:#eff6ff; color:#1d4ed8; font-weight:bold; font-size:12px; padding:4px 10px; border-radius:6px; margin-top:8px;">Професионален опит: ${escapeHtml(expYears)} ${Number(expYears) === 1 ? 'година' : 'години'}</div>`
            : '';

        const summary = escapeHtml(cvData.summary || '');
        const education = escapeHtml(cvData.education || '');
        const skills = Array.isArray(cvData.skills) ? cvData.skills : [];
        const projects = Array.isArray(cvData.projects) ? cvData.projects : [];
        const languages = Array.isArray(cvData.languages) ? cvData.languages : [];

        const photoHtml = cvPhotoDataUrl
            ? `<img src="${cvPhotoDataUrl}" style="width:105px; height:105px; object-fit:cover; border-radius:10px; border:1px solid #cbd5e1; margin-left:20px; flex-shrink:0;" />`
            : '';

        const container = document.createElement('div');
        container.style.cssText = 'width:680px; padding:36px; background:#ffffff; color:#1e293b; font-family:Arial, Helvetica, sans-serif; line-height:1.5;';

        container.innerHTML = `
            <div style="display:flex; justify-content:space-between; align-items:flex-start; border-bottom:2px solid #2563eb; padding-bottom:18px; margin-bottom:20px;">
                <div>
                    <h1 style="margin:0 0 4px 0; font-size:26px; color:#0f172a;">${fullName}</h1>
                    ${title ? `<div style="font-size:15px; font-weight:bold; color:#2563eb; margin-bottom:6px;">${title}</div>` : ''}
                    ${contacts ? `<div style="font-size:13px; color:#475569;">${contacts}</div>` : ''}
                    ${links ? `<div style="font-size:12.5px; margin-top:4px;">${links}</div>` : ''}
                    ${expBadge}
                </div>
                ${photoHtml}
            </div>

            ${summary ? `
            <div style="margin-bottom:20px;">
                <h2 style="font-size:13px; text-transform:uppercase; letter-spacing:0.6px; color:#2563eb; border-bottom:1px solid #e2e8f0; padding-bottom:4px; margin:0 0 8px 0;">Професионално резюме</h2>
                <p style="margin:0; font-size:13.5px; color:#334155;">${summary}</p>
            </div>` : ''}

            ${skills.length ? `
            <div style="margin-bottom:20px;">
                <h2 style="font-size:13px; text-transform:uppercase; letter-spacing:0.6px; color:#2563eb; border-bottom:1px solid #e2e8f0; padding-bottom:4px; margin:0 0 8px 0;">Технически умения</h2>
                <div style="display:flex; flex-wrap:wrap; gap:6px;">
                    ${skills.map(s => `<span style="background:#f1f5f9; color:#0f172a; border:1px solid #cbd5e1; padding:3px 9px; border-radius:6px; font-size:12.5px; font-weight:500;">${escapeHtml(s)}</span>`).join('')}
                </div>
            </div>` : ''}

            ${projects.length ? `
            <div style="margin-bottom:20px;">
                <h2 style="font-size:13px; text-transform:uppercase; letter-spacing:0.6px; color:#2563eb; border-bottom:1px solid #e2e8f0; padding-bottom:4px; margin:0 0 8px 0;">Ключови проекти</h2>
                <ul style="margin:0; padding-left:18px; font-size:13.5px; color:#334155;">
                    ${projects.map(p => `<li style="margin-bottom:5px;">${escapeHtml(p)}</li>`).join('')}
                </ul>
            </div>` : ''}

            ${education ? `
            <div style="margin-bottom:20px;">
                <h2 style="font-size:13px; text-transform:uppercase; letter-spacing:0.6px; color:#2563eb; border-bottom:1px solid #e2e8f0; padding-bottom:4px; margin:0 0 8px 0;">Образование</h2>
                <p style="margin:0; font-size:13.5px; color:#334155;">${education}</p>
            </div>` : ''}

            ${languages.length ? `
            <div>
                <h2 style="font-size:13px; text-transform:uppercase; letter-spacing:0.6px; color:#2563eb; border-bottom:1px solid #e2e8f0; padding-bottom:4px; margin:0 0 8px 0;">Езици</h2>
                <ul style="margin:0; padding-left:18px; font-size:13.5px; color:#334155;">
                    ${languages.map(lang => `<li style="margin-bottom:4px;">${escapeHtml(lang)}</li>`).join('')}
                </ul>
            </div>` : ''}
        `;

        const safeFileName = (cvData.full_name || 'CV').replace(/[^a-zA-Zа-яА-Я0-9_-]/g, '_');
        const opt = {
            margin: 10,
            filename: `${safeFileName}.pdf`,
            image: { type: 'jpeg', quality: 0.95 },
            html2canvas: { scale: 2, useCORS: true },
            jsPDF: { unit: 'mm', format: 'a4', orientation: 'portrait' }
        };

        html2pdf().set(opt).from(container).save();
    }

})();
