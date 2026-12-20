export interface HandsFreeVoiceCallbacks {
  onUserSpeechStart?: () => void
  onUserUtterance: (wavBlob: Blob) => void | Promise<void>
  onStatusChange?: (status: 'initializing' | 'listening' | 'speaking' | 'error') => void
  onError?: (message: string) => void
}

export interface HandsFreeVoiceHandle {
  pause: () => Promise<void>
  resume: () => Promise<void>
  destroy: () => Promise<void>
}

function downsampleTo16k(samples: Float32Array, inputSampleRate: number): Float32Array {
  if (inputSampleRate === 16000) return samples
  const ratio = inputSampleRate / 16000
  const outLength = Math.max(1, Math.round(samples.length / ratio))
  const result = new Float32Array(outLength)
  for (let i = 0; i < outLength; i++) {
    const start = Math.floor(i * ratio)
    const end = Math.min(samples.length, Math.floor((i + 1) * ratio))
    let sum = 0
    let count = 0
    for (let j = start; j < end; j++) {
      sum += samples[j]
      count += 1
    }
    result[i] = count > 0 ? sum / count : 0
  }
  return result
}

function encodeWav16k(samples: Float32Array): Blob {
  const sampleRate = 16000
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buffer)
  const writeStr = (offset: number, str: string) => {
    for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i))
  }
  writeStr(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * 2, true)
  writeStr(8, 'WAVE')
  writeStr(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeStr(36, 'data')
  view.setUint32(40, samples.length * 2, true)
  let offset = 44
  for (let i = 0; i < samples.length; i++) {
    const clamped = Math.max(-1, Math.min(1, samples[i]))
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true)
    offset += 2
  }
  return new Blob([buffer], { type: 'audio/wav' })
}

/**
 * Continuous client-side Voice Agent:
 * - Hardware DSP (`echoCancellation`, `noiseSuppression`, `autoGainControl`)
 * - 250 Hz - 3400 Hz human vocal bandpass filter
 * - 250ms pre-roll ring buffer + trailing-silence trimming so ONLY the spoken
 *   slice (never empty silence) is encoded to 16kHz WAV and sent to the backend.
 */
export async function createHandsFreeVoiceAgent(
  callbacks: HandsFreeVoiceCallbacks,
): Promise<HandsFreeVoiceHandle> {
  callbacks.onStatusChange?.('initializing')

  const rawStream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
      channelCount: 1,
    },
    video: false,
  })

  const AudioCtx =
    window.AudioContext ||
    (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
  const audioCtx = new AudioCtx()
  if (audioCtx.state === 'suspended') {
    await audioCtx.resume().catch(() => {})
  }
  const source = audioCtx.createMediaStreamSource(rawStream)

  const highPass = audioCtx.createBiquadFilter()
  highPass.type = 'highpass'
  highPass.frequency.value = 140

  const lowPass = audioCtx.createBiquadFilter()
  lowPass.type = 'lowpass'
  lowPass.frequency.value = 4500

  const processor = audioCtx.createScriptProcessor(2048, 1, 1)
  const silentGain = audioCtx.createGain()
  silentGain.gain.value = 0

  source.connect(highPass)
  highPass.connect(lowPass)
  lowPass.connect(processor)
  processor.connect(silentGain)
  silentGain.connect(audioCtx.destination)

  const sampleRate = audioCtx.sampleRate || 48000
  const maxPreRollChunks = Math.max(2, Math.round((0.25 * sampleRate) / 2048))
  const preRoll: Float32Array[] = []
  let activeChunks: Float32Array[] = []
  let activeFlags: boolean[] = []

  let destroyed = false
  let paused = false
  let isSpeaking = false
  let speechStartMs = 0
  let lastVoiceMs = 0
  let peakRms = 0
  let noiseFloor = 0.01
  let calibrated = 0

  const finalizeUtterance = () => {
    // Strip leading/trailing silence AND long internal silence gaps (>3 silent chunks)
    const keptChunks: Float32Array[] = []
    const keptFlags: boolean[] = []
    let silentRun = 0
    let seenVoice = false
    for (let i = 0; i < activeChunks.length; i++) {
      if (activeFlags[i]) {
        seenVoice = true
        silentRun = 0
        keptChunks.push(activeChunks[i])
        keptFlags.push(true)
      } else if (seenVoice && silentRun < 3) {
        silentRun += 1
        keptChunks.push(activeChunks[i])
        keptFlags.push(false)
      }
    }
    while (keptChunks.length > 0 && !keptFlags[keptFlags.length - 1]) {
      keptChunks.pop()
      keptFlags.pop()
    }
    activeChunks = []
    activeFlags = []

    const totalLen = keptChunks.reduce((acc, c) => acc + c.length, 0)
    const durationMs = (totalLen / sampleRate) * 1000
    const voicedCount = keptFlags.filter(Boolean).length
    if (durationMs < 300 || voicedCount < 2 || peakRms < Math.max(0.016, noiseFloor * 2.2)) {
      return // Drop micro-bursts, clicks, and ambient noise
    }
    const merged = new Float32Array(totalLen)
    let pos = 0
    for (const c of keptChunks) {
      merged.set(c, pos)
      pos += c.length
    }
    const pcm16k = downsampleTo16k(merged, sampleRate)
    const wavBlob = encodeWav16k(pcm16k)
    void callbacks.onUserUtterance(wavBlob)
  }

  processor.onaudioprocess = (ev) => {
    if (destroyed || paused) return
    const input = ev.inputBuffer.getChannelData(0)
    const frameCopy = new Float32Array(input)

    let sum = 0
    for (let i = 0; i < frameCopy.length; i++) sum += frameCopy[i] * frameCopy[i]
    const rms = Math.sqrt(sum / frameCopy.length)
    const now = performance.now()

    if (calibrated < 8) {
      noiseFloor = noiseFloor * 0.75 + rms * 0.25
      calibrated += 1
    } else if (!isSpeaking) {
      noiseFloor = noiseFloor * 0.96 + Math.min(rms, 0.035) * 0.04
    }

    const startThreshold = Math.max(0.014, noiseFloor * 2.4)
    const keepThreshold = Math.max(0.008, noiseFloor * 1.6)

    if (!isSpeaking) {
      preRoll.push(frameCopy)
      if (preRoll.length > maxPreRollChunks) preRoll.shift()

      if (rms >= startThreshold) {
        if (speechStartMs === 0) speechStartMs = now
        if (now - speechStartMs >= 120) {
          isSpeaking = true
          lastVoiceMs = now
          peakRms = rms
          activeChunks = [...preRoll]
          activeFlags = preRoll.map(() => true)
          preRoll.length = 0
          callbacks.onStatusChange?.('speaking')
          callbacks.onUserSpeechStart?.()
        }
      } else {
        speechStartMs = 0
      }
    } else {
      const voiced = rms >= keepThreshold
      activeChunks.push(frameCopy)
      activeFlags.push(voiced)
      if (rms > peakRms) peakRms = rms

      if (voiced) {
        lastVoiceMs = now
      } else if (now - lastVoiceMs >= 900) {
        isSpeaking = false
        speechStartMs = 0
        callbacks.onStatusChange?.('listening')
        finalizeUtterance()
      }
    }
  }

  callbacks.onStatusChange?.('listening')

  return {
    pause: async () => {
      paused = true
      isSpeaking = false
      activeChunks = []
      activeFlags = []
    },
    resume: async () => {
      if (audioCtx.state === 'suspended') {
        await audioCtx.resume().catch(() => {})
      }
      paused = false
      callbacks.onStatusChange?.('listening')
    },
    destroy: async () => {
      destroyed = true
      processor.disconnect()
      silentGain.disconnect()
      rawStream.getTracks().forEach((t) => t.stop())
      await audioCtx.close().catch(() => {})
    },
  }
}
