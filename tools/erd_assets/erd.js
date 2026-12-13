// Placeholder renderer (replaced in a later task). Text goes in only through textContent.
(function () {
  var data = JSON.parse(document.getElementById("erd-data").textContent);
  var root = document.getElementById("erd");
  data.models.forEach(function (model) {
    model.nodes.forEach(function (n) {
      var el = document.createElement("div");
      el.setAttribute("class", "node");
      el.textContent = n.name;
      root.appendChild(el);
    });
  });
})();
