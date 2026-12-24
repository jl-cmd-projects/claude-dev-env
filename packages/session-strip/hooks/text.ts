export function clip(text: string, limit: number): string {
  const points = [...text.replace(/\s+/g, ' ').trim()]
  return points.length > limit ? `${points.slice(0, limit - 1).join('').trimEnd()}…` : points.join('')
}
