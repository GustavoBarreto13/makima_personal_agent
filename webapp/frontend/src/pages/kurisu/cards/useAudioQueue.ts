import { useCallback, useEffect, useRef, useState } from 'react'
import type { Assets } from './media'
import { solo } from './solo'

export function useAudioQueue(names: string[], assets: Assets, autoplay: boolean) {
  const [playing, setPlaying] = useState(false)
  const [index, setIndex] = useState(0)
  const [speed, setSpeed] = useState(1)
  const [error, setError] = useState('')
  const audio = useRef<HTMLAudioElement | null>(null)
  const analyser = useRef<AnalyserNode | null>(null)
  const context = useRef<AudioContext | null>(null)
  const rate = useRef(1)
  const stop = useCallback(() => {
    if (audio.current) {
      audio.current.onended = null
      audio.current.onerror = null
      audio.current.pause()
      audio.current = null
    }
    analyser.current?.disconnect()
    analyser.current = null
    setPlaying(false)
  }, [])

  const play = useCallback((start = 0) => {
    stop()
    solo(stop)
    setError('')
    const player = new Audio()
    audio.current = player
    try {
      if (window.AudioContext) {
        const ctx = context.current ??= new AudioContext()
        if (ctx.state === 'suspended') void ctx.resume().catch(() => {})
        if (ctx.state === 'running') {
          const meter = ctx.createAnalyser()
          meter.fftSize = 128
          ctx.createMediaElementSource(player).connect(meter).connect(ctx.destination)
          analyser.current = meter
        }
      }
    } catch { analyser.current = null }
    function next(i: number) {
      if (audio.current !== player) return
      while (i < names.length && !assets.has(names[i])) i++
      if (i >= names.length) { stop(); return }
      setIndex(i)
      player.src = assets.get(names[i])!
      player.playbackRate = rate.current
      player.onended = () => next(i + 1)
      player.onerror = () => { setError('Este áudio não abriu.'); next(i + 1) }
      const file = player.src
      setPlaying(true)
      void player.play()?.catch(() => {
        if (audio.current === player && player.src === file) {
          stop()
          setError('Toque em ouvir para reproduzir.')
        }
      })
    }
    next(start)
  }, [names, assets, stop])

  useEffect(() => {
    setIndex(0)
    setError('')
    if (autoplay && names.some(n => assets.has(n))) play()
    return stop
  }, [play, autoplay, names, assets, stop])
  useEffect(() => () => { void context.current?.close(); context.current = null }, [])
  function changeSpeed(next: number) {
    rate.current = next
    setSpeed(next)
    if (audio.current) audio.current.playbackRate = next
  }
  return { play, stop, isPlaying: () => !!audio.current && !audio.current.paused, names, playing, index, analyser, speed, changeSpeed, error }
}
