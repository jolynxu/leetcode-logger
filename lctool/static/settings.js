// Settings page: move topics up and down, and keep the hidden topic_order field in sync.
(function () {
  var list = document.getElementById("topic-order");
  var field = document.getElementById("topic_order");
  if (!list || !field) return;

  function sync() {
    var order = Array.prototype.map.call(list.children, function (li) { return li.getAttribute("data-topic"); });
    field.value = JSON.stringify(order);
  }

  list.addEventListener("click", function (e) {
    var btn = e.target.closest("button.mv");
    if (!btn) return;
    var li = btn.closest("li");
    if (btn.getAttribute("data-d") === "-1") {
      if (li.previousElementSibling) list.insertBefore(li, li.previousElementSibling);
    } else if (li.nextElementSibling) {
      list.insertBefore(li.nextElementSibling, li);
    }
    li.classList.add("moved");
    setTimeout(function () { li.classList.remove("moved"); }, 400);
    btn.focus();
    sync();
  });
  sync();
})();
