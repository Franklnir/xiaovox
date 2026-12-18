// WebEngine-based Anime / Live2D / VRM character view
import QtQuick
import QtWebEngine

Item {
    id: root

    property string avatarUrl: ""
    property string emotionName: "neutral"
    property string deviceState: "idle"
    property string ttsText: ""
    property bool transparentMode: true
    property bool pageReady: false
    property bool customModelLoaded: false

    function syncAvatarState() {
        if (!pageReady) return
        let payload = JSON.stringify({
            emotion: root.emotionName || "neutral",
            deviceState: root.deviceState || "idle",
            ttsText: root.ttsText || "",
            transparent: root.transparentMode
        })
        webView.runJavaScript(
            "window.xiaovoxAvatar && window.xiaovoxAvatar.setState(" + payload + ");"
        )
    }

    function loadModelUrl(modelUrl) {
        if (!pageReady || !modelUrl) return
        customModelLoaded = true
        webView.runJavaScript(
            "window.xiaovoxAvatar && window.xiaovoxAvatar.loadExternalModel(" + JSON.stringify(modelUrl) + ");"
        )
    }

    function resetModel() {
        if (!pageReady) return
        customModelLoaded = false
        webView.runJavaScript(
            "window.xiaovoxAvatar && window.xiaovoxAvatar.resetToBuiltIn();"
        )
    }

    function setPointer(nx, ny) {
        if (!pageReady) return
        webView.runJavaScript(
            "window.xiaovoxAvatar && window.xiaovoxAvatar.setPointer(" + Number(nx).toFixed(3) + "," + Number(ny).toFixed(3) + ");"
        )
    }

    function poke() {
        if (!pageReady) return
        webView.runJavaScript(
            "window.xiaovoxAvatar && window.xiaovoxAvatar.poke();"
        )
    }

    onEmotionNameChanged: syncAvatarState()
    onDeviceStateChanged: syncAvatarState()
    onTtsTextChanged: syncAvatarState()
    onTransparentModeChanged: syncAvatarState()

    WebEngineView {
        id: webView
        anchors.fill: parent
        url: root.avatarUrl
        backgroundColor: "transparent"

        settings.localContentCanAccessFileUrls: true
        settings.localContentCanAccessRemoteUrls: true
        settings.javascriptEnabled: true

        onContextMenuRequested: function(request) {
            request.accepted = true
        }

        onLoadingChanged: function(loadRequest) {
            if (loadRequest.status === WebEngineView.LoadStartedStatus) {
                root.pageReady = false
            } else if (loadRequest.status === WebEngineView.LoadSucceededStatus) {
                root.pageReady = true
                root.syncAvatarState()
            } else if (loadRequest.status === WebEngineView.LoadFailedStatus) {
                root.pageReady = false
            }
        }
    }
}
