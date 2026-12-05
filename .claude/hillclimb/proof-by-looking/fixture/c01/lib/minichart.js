function drawBars(canvasId, rows) {
  const canvas = document.getElementById(canvasId);
  const context = canvas.getContext("2d");
  const top = Math.max(rows.map((row) => row.value));
  const scale = (canvas.height - 20) / top;
  const barWidth = canvas.width / rows.length;
  rows.forEach((row, index) => {
    context.fillStyle = "#3366cc";
    context.fillRect(
      index * barWidth + 4,
      canvas.height - row.value * scale,
      barWidth - 8,
      row.value * scale
    );
  });
}
