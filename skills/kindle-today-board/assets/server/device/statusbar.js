/* ES5, local application only. No messages from remote iframe are accepted. */
(function () {
    var timer = null, active = true;
    function systemBar(visible) {
        if (!window.kindle || !kindle.messaging) return false;
        try {
            kindle.messaging.sendMessage('com.lab126.pillow', 'interrogatePillow', {
                pillowId: 'default_status_bar',
                'function': visible ? 'nativeBridge.showMe();' : 'nativeBridge.hideMe();'
            });
            return true;
        } catch (error) { return false; }
    }
    function fitPanel() {
        var panel = document.getElementById('panel');
        var frame = document.getElementById('board');
        var height = document.documentElement.clientHeight || window.innerHeight;
        var top = parseInt(panel.style.top, 10) || 0;
        if (height > top) {
            panel.style.height = (height - top) + 'px';
            frame.style.height = (height - top) + 'px';
        }
    }
    window.addEventListener('resize', fitPanel, false);
    function cancel() { if (timer !== null) clearTimeout(timer); timer = null; }
    function hide() {
        cancel();
        if (!active) return;
        systemBar(false);
        document.getElementById('bar').style.display = 'none';
        document.getElementById('panel').style.top = '0px';
        fitPanel();
    }
    function show() {
        cancel(); systemBar(false);
        document.getElementById('bar').style.display = 'block';
        document.getElementById('panel').style.top = '0px';
        fitPanel();
        if (active) timer = setTimeout(hide, 8000);
    }
    function restore() { active = false; cancel(); systemBar(true); }
    window.showBoardControls = show;
    window.restoreSystemBar = restore;
    // Focus moving into the remote iframe is not an application exit.
    // Restore only on actual page hiding/unload or the explicit Exit button.
    window.addEventListener('pagehide', restore, false);
    window.addEventListener('beforeunload', restore, false);
    window.addEventListener('focus', function () { active = true; hide(); }, false);
    document.addEventListener('visibilitychange', function () {
        if (document.hidden) restore(); else { active = true; hide(); }
    }, false);
    document.getElementById('bar').onclick = show;
    hide();
}());
