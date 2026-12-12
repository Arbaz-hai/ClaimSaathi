const mic = document.querySelector("#mic");
const question = document.querySelector(".cw-question");
const language = document.documentElement.lang;
const hindi = language === "hi";
const statusLine = document.querySelector("#voice-status");
let recording;
let stream;
let timer;
let audio;

function stopSpeech() {
  window.speechSynthesis?.cancel();
  audio?.pause();
}
async function speak() {
  stopSpeech();
  const synth = window.speechSynthesis;
  const voice = synth?.getVoices().find(v => v.lang.toLowerCase().startsWith(language));
  if (hindi && !voice) {
    audio = new Audio("/audio/hi/" + encodeURIComponent(question.dataset.id) + ".mp3");
    try { await audio.play(); } catch { statusLine.textContent = "सवाल सुनने के लिए सुनें दबाएँ।"; }
  } else if (synth) {
    const speech = new SpeechSynthesisUtterance(question.textContent);
    speech.lang = hindi ? "hi-IN" : "en-IN";
    if (voice) speech.voice = voice;
    synth.speak(speech);
  }
}
document.querySelector("#listen")?.addEventListener("click", speak);
if (mic && document.querySelector("script[data-listen]").dataset.listen === "yes") speak();

mic?.addEventListener("click", async () => {
  if (recording?.state === "recording") { recording.stop(); return; }
  mic.disabled = true;
  stopSpeech();
  const label = mic.textContent;
  try {
    stream = await navigator.mediaDevices.getUserMedia({audio:true});
    recording = new MediaRecorder(stream);
    const chunks = [];
    recording.ondataavailable = e => { if(e.data.size) chunks.push(e.data); };
    recording.onstop = async () => {
      clearTimeout(timer);
      stream.getTracks().forEach(track => track.stop());
      mic.disabled = true;
      mic.textContent = label;
      statusLine.textContent = hindi ? "आवाज़ लिखी जा रही है…" : "Transcribing…";
      try {
        const response = await fetch("/workspace/voice?language="+language, {method:"POST",body:new Blob(chunks,{type:recording.mimeType})});
        const result = await response.json();
        if (!response.ok) throw Error(result.detail || "Transcription failed.");
        document.querySelector("#answer").value = result.transcript;
        statusLine.textContent = hindi ? "जवाब जाँचकर भेजें।" : "Review your answer, then send.";
      } catch(error) { statusLine.textContent = error.message; }
      finally { mic.disabled = false; }
    };
    recording.start();
    mic.textContent = mic.dataset.stop;
    statusLine.textContent = hindi ? "रिकॉर्डिंग जारी है…" : "Recording…";
    timer = setTimeout(()=>{if(recording.state==="recording") recording.stop();},30000);
  } catch {
    stream?.getTracks().forEach(track=>track.stop());
    statusLine.textContent = hindi ? "माइक्रोफ़ोन की अनुमति दें या जवाब लिखें।" : "Allow microphone access or type your answer.";
  } finally { mic.disabled = false; }
});
window.addEventListener("pagehide",()=>{
  clearTimeout(timer);
  if(recording) recording.onstop=null;
  stream?.getTracks().forEach(track=>track.stop());
  stopSpeech();
});
document.querySelector("#identity-upload")?.addEventListener("change", event => {
  const input = event.currentTarget;
  if (input.files.length) input.form.requestSubmit();
});
