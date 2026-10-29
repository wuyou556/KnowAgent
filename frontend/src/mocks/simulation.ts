/** Local-only timing used by the visual prototype. No IO or persistence. */
export function simulateProgress(
  onProgress: (progress: number) => void,
  onComplete: () => void,
): () => void {
  let progress = 0
  onProgress(progress)
  const timer = setInterval(() => {
    progress = Math.min(100, progress + 10)
    onProgress(progress)
    if (progress === 100) {
      clearInterval(timer)
      onComplete()
    }
  }, 180)
  return () => clearInterval(timer)
}
