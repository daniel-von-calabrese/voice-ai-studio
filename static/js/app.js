let mediaRecorder = null;
let recordedChunks = [];
let recordingUrl = null;
let recordingStartedAt = 0;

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
        clearBtn = root.querySelector('#clearBtn'),
        imageBtn = root.querySelector('#imageBtn'),
        imageInput = root.querySelector('#imageInput'),
        cameraBtn = root.querySelector('#cameraBtn'),
        cameraInput = root.querySelector('#cameraInput'),
        transcript = root.querySelector('#transcript'),
        cvOutput = root.querySelector('#cvOutput'),
        cvLegacy = root.querySelector('#cv');
        const textInputEl = document.getElementById('textInput');
        const sendTextBtnEl = document.getElementById('sendTextBtn');

    function note(s) {
        if (!log) return;
        log.textContent = (new Date().toLocaleTimeString() + ' ' + s + '\n' + log.textContent).slice(0, 4000);
    }

    function setState(s) {
        if (!state) return;
        state.textContent = 'Статус: ' + s;
    }

    function appendMessage(role, text) {
        if (!transcript || !text) return;
        const div = document.createElement('div');
        div.className = `msg ${role}`;
        div.textContent = text;
        transcript.appendChild(div);
        transcript.scrollTop = transcript.scrollHeight;
    }

    function updateCvDisplay(data) {
        latestCvData = data || {};
        const formatted = JSON.stringify(latestCvData, null, 2);
        if (cvOutput) cvOutput.textContent = formatted;
        if (cvLegacy) cvLegacy.textContent = formatted;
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

    function ensureSocketConnected() {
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
                if (m.type === "history" && m.turns) {
                    renderHistory(m.turns);
                    return;
                }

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

            // Когато отваряте WebSocket връзката, подайте ?cid=...
            const conversationId = getOrCreateConversationId();
//            const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
//            const ws = new WebSocket(`${wsProtocol}//${window.location.host}/ws/voice?cid=${encodeURIComponent(conversationId)}`);

            await ensureSocketConnected();
            stop.disabled = false;
            setState('Слушам (16 kHz PCM)');

//            const wsProtocol = window.location.protocol === 'https:' ? 'wss://' : 'ws://';
//            const selectedMode = localStorage.getItem("currentMode") ? localStorage.getItem("currentMode") : 'cv';
//            console.log(`${wsProtocol}${location.host}/ws/voice?mode=${selectedMode}&cid=${encodeURIComponent(conversationId)}`);
//            socket = new WebSocket(`${wsProtocol}${location.host}/ws/voice?mode=${selectedMode}&cid=${encodeURIComponent(conversationId)}`);
//            socket.binaryType = 'blob';
//
//            socket.onopen = () => {
//                stop.disabled = false;
//                setState('Слушам (16 kHz PCM)');
//                note('Връзката със сървъра е установена.');
//            };

//            function renderHistory(turns) {
//                if (!Array.isArray(turns) || turns.length === 0) return;
//
//                // Изчистваме чата преди да заредим историята (за да не се дублира при реконект)
//                const chatBox = document.getElementById("chatBox"); // или ID-то на вашия контейнер за съобщения
//                if (chatBox) chatBox.innerHTML = "";
//
//                turns.forEach((turn) => {
//                    if (turn.user_text) {
//                        // Тук ползвайте вашата функция за добавяне на съобщение (напр. appendMessage / addMessage)
//                        appendMessage("user", turn.user_text);
//                    }
//                    if (turn.assistant_text) {
//                        appendMessage("assistant", turn.assistant_text);
//                    }
//                });
//            }

//            socket.onmessage = async e => {
//                if (e.data instanceof Blob) {
//                    if (expectAudio) {
//                        expectAudio = false;
//                        silencePlayback();
//                        const mp3Blob = new Blob([e.data], { type: 'audio/mpeg' });
//                        const url = URL.createObjectURL(mp3Blob);
//                        player = new Audio(url);
//                        player.onended = () => URL.revokeObjectURL(url);
//                        player.onerror = (e) => {
//                                if (!player.getAttribute("src") || !player.error) {
//                                    return;
//                                }
//
//                            const errCode = player.error?.code;
//                            const errMsg = player.error?.message || "Неизвестна аудио грешка";
//                            console.error("Грешка при възпроизвеждане на аудио:", errCode, errMsg);
//                        }
//
//                        try {
//                            await player.play();
//                        } catch (err) {
//                            note('Натисни страницата за разрешаване на звук: ' + err.message);
//                        }
//                    }
//                    return;
//                }

                let m = JSON.parse(e.data);
                if (m.type === "ready") {
                    // Зареждаме историята от SQLite веднага при свързване!
                    if (m.history) {
                        renderHistory(m.history);
                    }
                }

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
                        note('Засечена реч');
                        break;
                    case 'processing':
                        setState('Обработвам...');
                        break;
                    case 'metrics':
                        note('STT ' + m.stt_ms + ' ms / LLM ' + m.llm_ms + ' ms / TTS ' + m.tts_ms + ' ms');
                        setState('Слушам');
                        break;
                    case 'error':
                        note('Грешка: ' + m.message);
                        setState('Грешка');
                        break;
                    default:
                        note(m.type);
                }
            };

            socket.onerror = () => note('WebSocket проблем');
            socket.onclose = (event) => {
                console.log('WebSocket затворен:', event.code, event.reason);
                setState('WebSocket прекъснат');
            };
        } catch (e) {
            note('Старт неуспешен: ' + e.message);
            end();
        }
    }

    function renderHistory(turns) {
        if (!Array.isArray(turns) || turns.length === 0) return;
        turns.forEach((turn) => {
            if (turn.user_text) {
                appendMessage("user", turn.user_text);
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
        const blob = new Blob([JSON.stringify(latestCvData, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'cv_data.json';
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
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
        updateCvDisplay({});
        note('Интерфейсът е изчистен.');
    }

    let pendingImages = [];

    function renderPendingImages() {
        const tray = document.getElementById('imageTray');
        const list = document.getElementById('imagePreviewList');
        const sendBtn = document.getElementById('sendImagesBtn');
        if (!tray || !list || !sendBtn) return;

        list.innerHTML = '';
        if (pendingImages.length === 0) {
            tray.style.display = 'none';
            return;
        }

        tray.style.display = 'flex';
        sendBtn.textContent = `🚀 Анализирай (${pendingImages.length})`;

        pendingImages.forEach((file, idx) => {
            const wrap = document.createElement('div');
            wrap.style.position = 'relative';
            wrap.style.display = 'inline-block';

            const img = document.createElement('img');
            img.src = URL.createObjectURL(file);
            img.alt = file.name;
            img.style.width = '72px';
            img.style.height = '72px';
            img.style.objectFit = 'cover';
            img.style.borderRadius = '6px';
            img.onload = () => URL.revokeObjectURL(img.src);

            const del = document.createElement('button');
            del.type = 'button';
            del.textContent = '×';
            del.style.cssText = 'position:absolute; top:-4px; right:-4px; width:20px; height:20px; padding:0; border-radius:50%; background:#dc2626; color:#fff; font-size:12px; line-height:1;';
            del.onclick = () => {
                pendingImages.splice(idx, 1);
                renderPendingImages();
            };

            wrap.appendChild(img);
            wrap.appendChild(del);
            list.appendChild(wrap);
        });
    }

    function queueImages(filesOrFile) {
        const files = Array.isArray(filesOrFile) ? filesOrFile : [filesOrFile];
        const valid = files.filter(f => f && f.type && f.type.startsWith('image/'));
        if (valid.length === 0) return;

        pendingImages.push(...valid);
        renderPendingImages();
        note(`Добавени снимки в кошницата: ${valid.length} (общо ${pendingImages.length})`);
    }

    async function handleImageUpload(files) {

        for (let x in files) {
            if (!files[x] || !files[x].type.startsWith("image/")) {
                return;
            }

            // 1. Показваме миниатюра на снимката в диалога
            if (transcript) {
                const div = document.createElement('div');
                div.className = 'msg user';
                const img = document.createElement('img');
                img.src = URL.createObjectURL(files[x]);
                img.alt = files[x].name;
                img.onload = () => URL.revokeObjectURL(img.src);
                div.appendChild(img);
                transcript.appendChild(div);
                transcript.scrollTop = transcript.scrollHeight;
            }
        }

        // Взимаме евентуален въпрос от текстовото поле (ако потребителят е написал нещо)
        const textInput = document.getElementById("textInput") || document.getElementById("messageInput");
        const userQuestion = textInput ? textInput.value.trim() : "";
        if (textInput && userQuestion) {
            textInput.value = "";
        }

//        // Показваме миниатюрата (и въпроса, ако има такъв) в чата
//        const reader = new FileReader();
//        reader.onload = (e) => {
//            const caption = userQuestion ? `<p>${userQuestion}</p>` : "";
//            appendMessage("user", `<img src="${e.target.result}" alt="Качена снимка">${caption}`);
//        };
//        reader.readAsDataURL(file);

        // Включваме индикатора за зареждане на LLaVA
        setVisionLoading(true, "Зареждане на LLaVA и анализ на снимката...");

        if (imageBtn) {
            imageBtn.disabled = true;
        }
        const prevState = state ? state.textContent.replace('Статус: ', '') : 'В готовност';
        setState('Анализирам снимката (LLaVA)...');
//        note('Качване на снимка: ' + file.name + ' (при първо пускане LLaVA зарежда ~10 сек.)');

        try {
            const validFiles = Array.isArray(files) ? files : [files];
            const descriptions = [];

            for (let i = 0; i < validFiles.length; i++) {
                const formData = new FormData();
                formData.append('image', validFiles[i]);
                if (userQuestion) {
                    formData.append('prompt', userQuestion);
                }

                const result = await fetch('/analyze-image', {
                    method: 'POST',
                    body: formData
                });

                if (!result.ok) {
                    const errData = await result.json().catch(() => ({}));
                    throw new Error(errData.detail || `HTTP ${result.status}`);
                }

                const data = await result.json();
                const desc = (data.description || '').trim();
                if (desc) {
                    descriptions.push(validFiles.length > 1 ? `[Снимка ${i + 1}]: ${desc}` : desc);
                }
            }

            const description = descriptions.join('\n\n');
            note('LLaVA анализ готов.');

            if (description) {
                const finalContext = userQuestion
                    ? `${description}\n\nВъпрос от потребителя: ${userQuestion}`
                    : description;

                // Отваряме WebSocket автоматично, ако микрофонът не е стартиран
                await ensureSocketConnected();

                if (socket && socket.readyState === WebSocket.OPEN) {
                    socket.send(JSON.stringify({
                        type: 'image_context',
                        description: finalContext
                    }));
                    setState('Обработвам...');
                } else {
                    appendMessage('assistant', description);
                    setState(prevState);
                }
            }
        } catch (err) {
            note('Грешка при анализ на снимка: ' + err.message);
            setState('Грешка');
        } finally {
            setVisionLoading(false);
            if (imageBtn) {
                imageBtn.disabled = false;
            }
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
    imageBtn.addEventListener('click', () => imageInput.click());
    imageInput.addEventListener('change', e => {
        if (e.target.files && e.target.files.length > 0) {
            console.log(e.target.files);
            console.log(Array.from(e.target.files));
            queueImages(Array.from(e.target.files));
            e.target.value = '';
        }
    });

    document.addEventListener("DOMContentLoaded", () => {
        const modeSelect = document.getElementById("modeSelect");
        if (modeSelect) {
            modeSelect.addEventListener("change", (event) => {
                changeMode(event.target.value);
            });
        }
    });

    if (cameraBtn && cameraInput) {
        cameraBtn.addEventListener('click', () => cameraInput.click());
        cameraInput.addEventListener('change', e => {
            if (e.target.files && e.target.files.length > 0) {
                console.log(e.target.files);
                console.log(Array.from(e.target.files));
                queueImages(Array.from(e.target.files));
                e.target.value = '';
            }
        });
    }

    function changeMode(value) {
      const mode = document.getElementById("modeSelect").value;
      // Save the mode in localStorage or send it to backend
      localStorage.setItem("currentMode", mode);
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

    document.addEventListener("paste", (event) => {
        const items = event.clipboardData?.items;
        if (!items) {
            return;
        }

        for (const item of items) {
            if (item.type.startsWith("image/")) {
                const file = item.getAsFile();
                if (file) {
                    event.preventDefault();
                    handleImageUpload(file);
                    break;
                }
            }
        }
    });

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

    document.addEventListener('click', async (e) => {
    const sendBtn = e.target.closest('#sendImagesBtn');
    if (sendBtn) {
        e.preventDefault();
        if (pendingImages.length === 0) return;
        const batch = [...pendingImages];
        pendingImages = [];
        renderPendingImages();
        await handleImageUpload(batch);
        return;
    }

    const clearImgBtn = e.target.closest('#clearImagesBtn');
    if (clearImgBtn) {
        e.preventDefault();
        pendingImages = [];
        renderPendingImages();
    }

    async function sendTextMessage() {
        const input = document.getElementById('textInput');
        if (!input) return;
        const txt = input.value.trim();
        if (!txt) return;

        // 1. Изчистваме полето и рисуваме балончето на потребителя веднага
        input.value = '';
        appendMessage('user', txt);

        await ensureSocketConnected();
        if (socket && socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: 'text_message', text: txt }));
            setState('Обработвам...');
        }
    }

    if (sendTextBtnEl) {
        sendTextBtnEl.addEventListener('click', sendTextMessage);
    }
    if (textInputEl) {
        textInputEl.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                sendTextMessage();
            }
        });
    }

});
})();
