// ============================================================
// CONFIG
// ============================================================
const SIGNALING_SERVER_URL = "ws://localhost:8765";
const CHUNK_SIZE = 16 * 1024; // 16KB per chunk, safe size for RTCDataChannel

// STUN server: free public server (Google's) that tells your browser
// its own public IP/port, needed because you're behind a router (NAT)
const ICE_SERVERS = {
  iceServers: [{ urls: "stun:stun.l.google.com:19302" }]
};

// ============================================================
// STATE
// ============================================================
let ws = null;
let peerConnection = null;
let dataChannel = null;
let isHost = false;
let roomCode = null;

// File receiving state (chunks arrive one by one, we reassemble)
let incomingFileInfo = null;
let incomingChunks = [];
let incomingBytesReceived = 0;

// ============================================================
// DOM ELEMENTS
// ============================================================
const createBtn = document.getElementById("createBtn");
const joinBtn = document.getElementById("joinBtn");
const joinInput = document.getElementById("joinInput");
const setupScreen = document.getElementById("setupScreen");
const roomCodeDisplay = document.getElementById("roomCodeDisplay");
const roomCodeText = document.getElementById("roomCodeText");
const statusBox = document.getElementById("statusBox");
const transferSection = document.getElementById("transferSection");
const fileInput = document.getElementById("fileInput");
const sendBtn = document.getElementById("sendBtn");
const progressWrap = document.getElementById("progressWrap");
const progressBar = document.getElementById("progressBar");
const downloadArea = document.getElementById("downloadArea");

function setStatus(text, connected = false) {
  statusBox.textContent = text;
  statusBox.className = "status" + (connected ? " connected" : "");
}

// ============================================================
// STEP 1: Connect to the signaling server (WebSocket)
// This is ONLY used to exchange setup info, never file data.
// ============================================================
function connectSignaling() {
  ws = new WebSocket(SIGNALING_SERVER_URL);

  ws.onopen = () => setStatus("Connected to signaling server...");

  ws.onmessage = async (event) => {
    const data = JSON.parse(event.data);

    if (data.type === "room_created") {
      roomCode = data.room_code;
      roomCodeText.textContent = roomCode;
      setupScreen.style.display = "none";
      roomCodeDisplay.style.display = "block";
      setStatus("Waiting for your friend to join...");
    }

    else if (data.type === "joined") {
      setStatus("Joined room. Waiting for connection...");
    }

    else if (data.type === "peer_joined") {
      // Host learns a guest arrived -> host starts the WebRTC offer
      setStatus("Friend joined! Establishing direct connection...");
      await createPeerConnection();
      dataChannel = peerConnection.createDataChannel("fileTransfer");
      setupDataChannel();

      const offer = await peerConnection.createOffer();
      await peerConnection.setLocalDescription(offer);
      ws.send(JSON.stringify({ type: "offer", sdp: offer }));
    }

    else if (data.type === "offer") {
      // Guest receives the offer, responds with an answer
      await createPeerConnection();
      await peerConnection.setRemoteDescription(data.sdp);
      const answer = await peerConnection.createAnswer();
      await peerConnection.setLocalDescription(answer);
      ws.send(JSON.stringify({ type: "answer", sdp: answer }));
    }

    else if (data.type === "answer") {
      // Host receives the answer, finalizes the connection
      await peerConnection.setRemoteDescription(data.sdp);
    }

    else if (data.type === "ice_candidate") {
      // Both sides exchange network path candidates
      if (data.candidate) {
        try {
          await peerConnection.addIceCandidate(data.candidate);
        } catch (e) {
          console.warn("Failed to add ICE candidate", e);
        }
      }
    }

    else if (data.type === "error") {
      setStatus("Error: " + data.message);
    }

    // Server tells us our partner's connection to the signaling server
    // dropped. This only matters before/during the WebRTC handshake --
    // once dataChannel is open, the two browsers no longer depend on
    // the signaling server at all, so this is purely a "handshake
    // failed" notice, not a "transfer failed" notice.
    else if (data.type === "peer_left") {
      if (!dataChannel || dataChannel.readyState !== "open") {
        setStatus("Your friend disconnected before the connection finished.");
        sendBtn.disabled = true;
      }
    }
  };
}

// ============================================================
// STEP 2: Set up the RTCPeerConnection
// This is the actual WebRTC object that manages the P2P link.
// ============================================================
async function createPeerConnection() {
  peerConnection = new RTCPeerConnection(ICE_SERVERS);

  // Whenever the browser discovers a new network path (ICE candidate),
  // send it to the other peer via the signaling server
  peerConnection.onicecandidate = (event) => {
    if (event.candidate) {
      ws.send(JSON.stringify({ type: "ice_candidate", candidate: event.candidate }));
    }
  };

  peerConnection.onconnectionstatechange = () => {
    if (peerConnection.connectionState === "connected") {
      setStatus("Direct P2P connection established!", true);
      transferSection.style.display = "block";
    }
  };

  // The GUEST doesn't create the data channel manually (host does that).
  // Instead, guest listens for the channel the host created.
  peerConnection.ondatachannel = (event) => {
    dataChannel = event.channel;
    setupDataChannel();
  };
}

// ============================================================
// STEP 3: Set up the data channel (this is what actually
// carries the file, directly between browsers)
// ============================================================
function setupDataChannel() {
  dataChannel.binaryType = "arraybuffer";

  dataChannel.onopen = () => {
    setStatus("Direct P2P connection established!", true);
    transferSection.style.display = "block";
  };

  dataChannel.onmessage = (event) => {
    handleIncomingData(event.data);
  };
}

// ============================================================
// STEP 4: Sending a file
// We can't just dump the whole file into the channel - we split
// it into small chunks so the browser can handle it smoothly.
// ============================================================
sendBtn.onclick = async () => {
  const file = fileInput.files[0];
  if (!file) { alert("Choose a file first"); return; }
  if (!dataChannel || dataChannel.readyState !== "open") {
    alert("Not connected yet");
    return;
  }

  // First, tell the receiver what's coming (name, size, type)
  dataChannel.send(JSON.stringify({
    type: "file_meta",
    name: file.name,
    size: file.size,
    fileType: file.type
  }));

  progressWrap.style.display = "block";

  let offset = 0;
  const reader = new FileReader();

  reader.onload = (e) => {
    dataChannel.send(e.target.result); // send this chunk
    offset += e.target.result.byteLength;
    progressBar.style.width = Math.floor((offset / file.size) * 100) + "%";

    if (offset < file.size) {
      readNextChunk();
    } else {
      setStatus("File sent successfully!", true);
    }
  };

  function readNextChunk() {
    const slice = file.slice(offset, offset + CHUNK_SIZE);
    reader.readAsArrayBuffer(slice);
  }

  readNextChunk();
};

// ============================================================
// STEP 5: Receiving a file
// Messages arrive as either JSON (metadata) or raw binary (chunks)
// ============================================================
function handleIncomingData(data) {
  if (typeof data === "string") {
    // This is metadata about an incoming file
    const parsed = JSON.parse(data);
    if (parsed.type === "file_meta") {
      incomingFileInfo = parsed;
      incomingChunks = [];
      incomingBytesReceived = 0;
      progressWrap.style.display = "block";
      setStatus("Receiving: " + parsed.name, true);
    }
  } else {
    // This is a raw binary chunk of the file
    incomingChunks.push(data);
    incomingBytesReceived += data.byteLength;

    const percent = Math.floor((incomingBytesReceived / incomingFileInfo.size) * 100);
    progressBar.style.width = percent + "%";

    if (incomingBytesReceived >= incomingFileInfo.size) {
      // All chunks received - reassemble into a downloadable file
      const blob = new Blob(incomingChunks, { type: incomingFileInfo.fileType });
      const url = URL.createObjectURL(blob);

      const link = document.createElement("a");
      link.href = url;
      link.download = incomingFileInfo.name;
      link.className = "download-link";
      link.textContent = "Download " + incomingFileInfo.name;
      downloadArea.appendChild(link);

      setStatus("File received!", true);
    }
  }
}

// ============================================================
// UI event wiring
// ============================================================
createBtn.onclick = () => {
  isHost = true;
  connectSignaling();
  ws.addEventListener("open", () => {
    ws.send(JSON.stringify({ type: "create" }));
  }, { once: true });
};

joinBtn.onclick = () => {
  const code = joinInput.value.trim().toUpperCase();
  if (code.length !== 6) { alert("Enter a valid 6-character room code"); return; }
  isHost = false;
  roomCode = code;
  connectSignaling();
  ws.addEventListener("open", () => {
    ws.send(JSON.stringify({ type: "join", room_code: code }));
    setupScreen.style.display = "none";
  }, { once: true });
};
