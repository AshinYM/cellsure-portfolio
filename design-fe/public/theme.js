// 첫 그리기 전에 저장된 테마를 적용해 깜박임을 막는다. 인라인 스크립트를 막는 CSP에서도 돌도록 파일로 둔다.
try {
  var theme = localStorage.getItem('cellsure.theme')
  if (theme === 'light' || theme === 'dark') document.documentElement.dataset.theme = theme
} catch (e) {
  // 저장소를 막아 둔 브라우저에서는 시스템 설정을 따른다.
}
