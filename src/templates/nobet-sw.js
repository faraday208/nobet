// Nobet bildirim iscisi: yalnizca bildirimi gosterir ve tiklamada panoyu one alir.
// Onbellek yok (fetch dinleyicisi yok); sunucu token'i buraya hic gelmez.
self.addEventListener("install", function () { self.skipWaiting(); });
self.addEventListener("activate", function (event) {
  event.waitUntil(self.clients.claim());
});
self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (list) {
      for (var i = 0; i < list.length; i += 1) {
        var url = new URL(list[i].url);
        if (url.origin === self.location.origin && "focus" in list[i]) {
          return list[i].focus();
        }
      }
      return self.clients.openWindow("/");
    })
  );
});
