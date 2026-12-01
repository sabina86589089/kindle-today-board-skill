/* ES5: fetch a complete page before replacing it; keep the last screen offline. */
(function () {
    var root = document.querySelector('.board-content');
    var delay = parseInt(root.getAttribute('data-refresh-seconds'), 10) * 1000;
    var timer = null, request = null, deadline = null, stopped = false;
    function schedule(ms) { if (!stopped) timer = setTimeout(refresh, ms); }
    function refresh() {
        var finished = false;
        function finish(ok) {
            if (finished || stopped) return;
            finished = true;
            clearTimeout(deadline);
            if (ok) {
                var html = request.responseText;
                if (html.indexOf('class="board-content"') !== -1 && /<\/html>\s*$/i.test(html)) {
                    document.open(); document.write(html); document.close(); return;
                }
            }
            schedule(15000);
        }
        try {
            request = new XMLHttpRequest();
            request.open('GET', window.location.href, true);
            request.onreadystatechange = function () {
                if (request.readyState === 4) finish(request.status === 200);
            };
            request.onerror = function () { finish(false); };
            deadline = setTimeout(function () { finish(false); request.abort(); }, 10000);
            request.send(null);
        } catch (error) { finish(false); }
    }
    window.addEventListener('pagehide', function () {
        stopped = true; clearTimeout(timer); clearTimeout(deadline);
        if (request) request.abort();
    }, false);
    schedule(delay || 60000);
}());
