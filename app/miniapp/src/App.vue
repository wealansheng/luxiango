<script lang="ts">
export default {};
</script>

<style>
page {
  --primary: #2563eb;
  --ink: #152439;
  --muted: #59697f;
  --surface: #ffffff;
  --background: #f7f9fc;
  --border: #e2e8f1;
  --error: #b42318;
  background: var(--background);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 16px;
}
view, text, button, textarea { box-sizing: border-box; }
button { margin: 0; font-family: inherit; }
button::after { border: none; }
button:focus-visible, textarea:focus-visible { outline: 3px solid #93b4fd; outline-offset: 3px; }
</style>
