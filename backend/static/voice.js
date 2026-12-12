(() => {
  const mic = document.querySelector("#mic");
  const question = document.querySelector(".cw-question");
  const language = document.documentElement.lang;
  const hindi = language === "hi";
  const statusLine = document.querySelector("#voice-status");
  const talk = document.querySelector("#talk");
  const answer = document.querySelector("#answer");
  let recording;
  let timer;
  let audio;
  let generation = 0;

  function stopSpeech() {
    window.speechSynthesis?.cancel();
    audio?.pause();
  }
  async function speak() {
    stopSpeech();
    const synth = window.speechSynthesis;
    const voice = synth
      ?.getVoices()
      .find((v) => v.lang.toLowerCase().startsWith(language));
    if (hindi && !voice) {
      audio = new Audio(
        "/audio/hi/" + encodeURIComponent(question.dataset.id) + ".mp3",
      );
      try {
        await audio.play();
      } catch {
        statusLine.textContent = "सवाल सुनने के लिए सुनें दबाएँ।";
      }
    } else if (synth) {
      const speech = new SpeechSynthesisUtterance(question.textContent.trim());
      speech.lang = hindi ? "hi-IN" : "en-IN";
      if (voice) speech.voice = voice;
      synth.speak(speech);
    } else {
      statusLine.textContent =
        "Speech playback is unavailable in this browser.";
    }
  }
  document.querySelector("#listen")?.addEventListener("click", speak);
  if (
    mic &&
    document.querySelector("script[data-listen]")?.dataset.listen === "yes"
  )
    speak();

  const originalLabel = mic?.querySelector("span").textContent;
  function controls(mode) {
    const active = mode === "recording";
    mic.disabled = mode === "busy";
    mic.classList.toggle("recording", active);
    mic.querySelector("span").textContent = active
      ? mic.dataset.stop
      : originalLabel;
    for (const selector of ["#listen", "#answer", "#send"])
      document.querySelector(selector).disabled = mode !== "idle";
  }
  function cleanup() {
    generation++;
    clearTimeout(timer);
    if (recording) {
      recording.onstop = null;
      recording.stream.getTracks().forEach((track) => track.stop());
      recording = null;
    }
    stopSpeech();
    if (mic) {
      controls("idle");
      statusLine.textContent = "";
    }
  }
  async function record() {
    if (recording?.state === "recording") {
      recording.stop();
      return;
    }
    const current = ++generation;
    stopSpeech();
    controls("busy");
    statusLine.textContent = hindi
      ? "माइक्रोफ़ोन की अनुमति दें…"
      : "Waiting for microphone access…";
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (generation !== current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const recorder = new MediaRecorder(stream);
      recording = recorder;
      const chunks = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size) chunks.push(e.data);
      };
      recorder.onstop = async () => {
        clearTimeout(timer);
        stream.getTracks().forEach((track) => track.stop());
        controls("busy");
        statusLine.textContent = hindi
          ? "आवाज़ लिखी जा रही है…"
          : "Transcribing on this computer…";
        try {
          const result = await fetch("/workspace/voice?language=" + language, {
            method: "POST",
            body: new Blob(chunks, { type: recorder.mimeType }),
            signal: AbortSignal.timeout(120000),
          });
          const data = await result.json();
          if (!result.ok) throw Error(data.detail);
          if (current !== generation) return;
          answer.value = data.transcript;
          statusLine.textContent = hindi
            ? "जवाब जाँचकर भेजें।"
            : "Review the transcript, then send.";
        } catch (error) {
          if (current === generation)
            statusLine.textContent = hindi
              ? "आवाज़ साफ़ नहीं मिली। फिर से बोलें या टाइप करें।"
              : error.message || "Please try again or type your answer.";
        } finally {
          if (current === generation) {
            controls("idle");
            answer.focus();
          }
        }
      };
      recorder.start();
      controls("recording");
      statusLine.textContent = hindi
        ? "रिकॉर्डिंग जारी है…"
        : "Listening… Stop when you’re done.";
      timer = setTimeout(() => {
        if (recorder.state === "recording") recorder.stop();
      }, 30000);
    } catch {
      stream?.getTracks().forEach((track) => track.stop());
      if (current !== generation) return;
      controls("idle");
      statusLine.textContent = hindi
        ? "माइक्रोफ़ोन की अनुमति दें या जवाब लिखें।"
        : "Allow microphone access, or type your answer below.";
      answer.focus();
    }
  }
  mic?.addEventListener("click", record);
  document.querySelectorAll("[data-talk]").forEach((button) =>
    button.addEventListener("click", () => {
      talk.showModal();
      if (button.dataset.talk === "voice") record();
      else answer.focus();
    }),
  );
  talk?.addEventListener("close", cleanup);
  window.addEventListener("pagehide", cleanup);
})();
