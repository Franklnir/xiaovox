// 主窗口 - 支持桌面悬浮透明动漫角色模式与完整控制面板切换
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"
import "../components"

AppWindow {
    id: root

    property bool isCompact: !!(mainModel && mainModel.compactMode)

    width: isCompact ? 290 : 420
    height: isCompact ? 340 : 520
    minimumWidth: isCompact ? 210 : 360
    minimumHeight: isCompact ? 240 : 420
    title: ""
    flags: (mainModel && mainModel.floatingMode)
        ? (Qt.FramelessWindowHint | Qt.Window | Qt.WindowStaysOnTopHint)
        : (Qt.FramelessWindowHint | Qt.Window)
    transparentBackground: !!(mainModel && mainModel.transparentMode)
    // 由 QmlAppHost.show_root 控制显示；避免 QML 加载瞬间抢焦点
    visible: false

    // 右键菜单（精简模式下随时可调出设置、对话、切换完整面板或隐藏到托盘）
    Menu {
        id: petContextMenu

        MenuItem {
            text: (mainModel && mainModel.buttonText) ? mainModel.buttonText : i18n.s["main.button.hold_to_talk"]
            onTriggered: {
                if (!eventBridge) return
                if (mainModel && mainModel.autoMode) eventBridge.onAutoStart()
                else eventBridge.onManualToggle()
            }
        }
        MenuItem {
            text: i18n.s["main.button.abort_chat"]
            onTriggered: if (eventBridge) eventBridge.onAbort()
        }
        MenuItem {
            text: (mainModel && mainModel.modeText) ? ("Mode: " + mainModel.modeText) : "Toggle Auto/Manual"
            onTriggered: if (eventBridge) eventBridge.onAutoToggle()
        }
        MenuSeparator {}
        MenuItem {
            text: root.isCompact ? "Show Full Controls" : "Compact Floating Mode"
            onTriggered: if (mainModel) mainModel.toggleCompactMode()
        }
        MenuItem {
            text: (mainModel && mainModel.floatingMode) ? "Always on Top ✓" : "Always on Top"
            onTriggered: if (mainModel) mainModel.toggleFloatingMode()
        }
        MenuItem {
            text: (mainModel && mainModel.transparentMode) ? "Transparent BG ✓" : "Transparent BG"
            onTriggered: if (mainModel) mainModel.toggleTransparentMode()
        }
        MenuItem {
            text: (mainModel && mainModel.avatarMode === "emoji") ? "Use Anime Avatar" : "Use Emoji GIF"
            onTriggered: if (mainModel) mainModel.toggleAvatarMode()
        }
        MenuItem {
            text: "Load VRM Model..."
            enabled: avatarLoader.status === Loader.Ready && (!mainModel || mainModel.avatarMode === "anime")
            onTriggered: {
                if (typeof avatarService !== "undefined" && avatarService && avatarLoader.item) {
                    let url = avatarService.pickModelFileUrl()
                    if (url && url.length > 0) {
                        avatarLoader.item.loadModelUrl(url)
                    }
                }
            }
        }
        MenuSeparator {}
        MenuItem {
            text: i18n.s["main.button.settings"]
            onTriggered: if (eventBridge) eventBridge.onOpenSettings()
        }
        MenuItem {
            text: "Hide to Tray"
            onTriggered: root.hide()
        }
        MenuItem {
            text: "Quit"
            onTriggered: if (eventBridge) eventBridge.onQuitRequest()
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // 自定义标题栏（仅完整控制面板模式下显示）
        TitleBar {
            Layout.fillWidth: true
            visible: !root.isCompact
            showMaximize: true
            transparentMode: root.transparentBackground
            onMinimizeClicked: root.showMinimized()
            onMaximizeClicked: {
                if (root.visibility === Window.FullScreen || root.visibility === Window.Maximized) {
                    root.showNormal()
                } else {
                    root.showMaximized()
                }
            }
            onCloseClicked: {
                if (eventBridge) eventBridge.onQuitRequest()
            }
        }

        // 主体区域
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: "transparent"

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.isCompact ? 6 : Theme.spacingMd
                spacing: root.isCompact ? 4 : Theme.spacingMd

                // 完整模式顶部状态栏
                Rectangle {
                    visible: !root.isCompact
                    Layout.fillWidth: !root.transparentBackground
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: root.transparentBackground ? Math.min(parent.width, statusLabelText.implicitWidth + 32) : parent.width
                    Layout.preferredHeight: root.transparentBackground ? 30 : 40
                    color: root.transparentBackground ? "#D9E8F3FF" : Theme.primaryLight
                    radius: root.transparentBackground ? 15 : Theme.radiusMd
                    border.width: root.transparentBackground ? 1 : 0
                    border.color: "#402196F3"

                    Text {
                        id: statusLabelText
                        anchors.centerIn: parent
                        text: (mainModel && mainModel.statusText) ? mainModel.statusText : i18n.s["main.status.idle"]
                        font.pixelSize: root.transparentBackground ? Theme.fontSizeSm : Theme.fontSizeMd
                        font.weight: Font.Bold
                        color: Theme.primaryText
                    }
                }

                // 表情 / 动漫角色显示区域（精简模式下全区可拖拽移动窗口）
                Item {
                    id: avatarStage
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: root.isCompact ? 150 : 180

                    property string currentEmotionUrl: (mainModel && mainModel.emotionUrl) ? mainModel.emotionUrl : ""
                    property bool useAnimeAvatar: !(mainModel && mainModel.avatarMode === "emoji")
                        && !!(mainModel && mainModel.avatarUrl && mainModel.avatarUrl.length > 0)
                        && avatarLoader.status !== Loader.Error

                    Loader {
                        id: avatarLoader
                        anchors.fill: parent
                        active: parent.useAnimeAvatar || (mainModel && mainModel.avatarMode === "anime" && mainModel.avatarUrl.length > 0)
                        visible: parent.useAnimeAvatar && status === Loader.Ready
                        source: "../components/AnimeAvatarView.qml"

                        onLoaded: {
                            item.avatarUrl = Qt.binding(function() { return mainModel ? mainModel.avatarUrl : "" })
                            item.emotionName = Qt.binding(function() { return mainModel ? mainModel.emotionName : "neutral" })
                            item.deviceState = Qt.binding(function() { return mainModel ? mainModel.deviceState : "idle" })
                            item.ttsText = Qt.binding(function() { return mainModel ? mainModel.ttsText : "" })
                            item.transparentMode = Qt.binding(function() { return root.transparentBackground })
                        }
                    }

                    AnimatedImage {
                        anchors.centerIn: parent
                        width: Math.max(Math.min(parent.width, parent.height) * 0.72, 60)
                        height: width
                        source: parent.currentEmotionUrl
                        fillMode: Image.PreserveAspectFit
                        playing: true
                        visible: !parent.useAnimeAvatar
                            && parent.currentEmotionUrl.length > 0
                            && parent.currentEmotionUrl.indexOf("file://") === 0
                    }

                    Text {
                        anchors.centerIn: parent
                        text: parent.currentEmotionUrl.indexOf("file://") !== 0 ? (parent.currentEmotionUrl || "😊") : ""
                        font.pixelSize: 80
                        visible: !parent.useAnimeAvatar && parent.currentEmotionUrl.indexOf("file://") !== 0
                    }

                    // 拖拽 + 眼神跟随 + 点击互动 + 右键菜单层
                    MouseArea {
                        id: characterDragArea
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        hoverEnabled: true
                        cursorShape: _dragging && _moved ? Qt.ClosedHandCursor : Qt.OpenHandCursor

                        property real _pressX: 0
                        property real _pressY: 0
                        property bool _dragging: false
                        property bool _moved: false
                        property bool _systemMoveAttempted: false
                        property double _lastPointerAt: 0

                        onPressed: function(mouse) {
                            if (mouse.button === Qt.RightButton) {
                                petContextMenu.popup()
                                return
                            }
                            _pressX = mouse.x
                            _pressY = mouse.y
                            _moved = false
                            _systemMoveAttempted = false
                            _dragging = true
                        }

                        onPositionChanged: function(mouse) {
                            let now = Date.now()
                            if (avatarLoader.item && now - _lastPointerAt > 32) {
                                _lastPointerAt = now
                                let nx = (mouse.x / Math.max(width, 1) - 0.5) * 2
                                let ny = (mouse.y / Math.max(height, 1) - 0.5) * 2
                                avatarLoader.item.setPointer(nx, ny)
                            }
                            if (!_dragging || !(mouse.buttons & Qt.LeftButton)) return
                            let dx = mouse.x - _pressX
                            let dy = mouse.y - _pressY
                            if (Math.abs(dx) > 3 || Math.abs(dy) > 3) {
                                _moved = true
                            }
                            if (_moved) {
                                if (root.visibility === Window.Maximized) {
                                    root.showNormal()
                                }
                                if (Qt.platform.os !== "windows" && !_systemMoveAttempted) {
                                    _systemMoveAttempted = true
                                    if (root.startSystemMove()) {
                                        _dragging = false
                                        _moved = false
                                        return
                                    }
                                }
                                root.x += dx
                                root.y += dy
                            }
                        }

                        onReleased: function(mouse) {
                            if (mouse.button === Qt.LeftButton && !_moved && avatarLoader.item) {
                                avatarLoader.item.poke()
                            }
                            _dragging = false
                            _moved = false
                            _systemMoveAttempted = false
                        }

                        onCanceled: {
                            _dragging = false
                            _moved = false
                            _systemMoveAttempted = false
                        }

                        onExited: {
                            if (avatarLoader.item) {
                                avatarLoader.item.setPointer(0, 0)
                            }
                        }

                        onDoubleClicked: function(mouse) {
                            if (mouse.button === Qt.LeftButton && mainModel) {
                                mainModel.toggleCompactMode()
                            }
                        }
                    }

                    // 精简模式下仅悬停时显示的极简悬浮按钮（菜单 / 隐藏）
                    Row {
                        visible: root.isCompact
                        opacity: (characterDragArea.containsMouse || hoverMenuArea.containsMouse || hoverHideArea.containsMouse) ? 0.92 : 0.0
                        anchors.top: parent.top
                        anchors.right: parent.right
                        anchors.margins: 4
                        spacing: 6

                        Behavior on opacity {
                            NumberAnimation { duration: 150 }
                        }

                        Rectangle {
                            width: 24
                            height: 24
                            radius: 12
                            color: hoverMenuArea.containsMouse ? "#CC1D2129" : "#991D2129"

                            Text {
                                anchors.centerIn: parent
                                text: "☰"
                                font.pixelSize: 12
                                color: "#FFFFFF"
                            }
                            MouseArea {
                                id: hoverMenuArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: petContextMenu.popup()
                            }
                        }

                        Rectangle {
                            width: 24
                            height: 24
                            radius: 12
                            color: hoverHideArea.containsMouse ? "#CCEF4444" : "#991D2129"

                            Text {
                                anchors.centerIn: parent
                                text: "×"
                                font.pixelSize: 14
                                font.weight: Font.Bold
                                color: "#FFFFFF"
                            }
                            MouseArea {
                                id: hoverHideArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.hide()
                            }
                        }
                    }

                    // 完整模式左上角表情标签
                    Rectangle {
                        visible: !root.isCompact
                        anchors.top: parent.top
                        anchors.left: parent.left
                        height: 22
                        width: emotionBadgeText.implicitWidth + 14
                        radius: 11
                        color: Theme.backgroundSecondary
                        border.width: 1
                        border.color: Theme.border
                        opacity: 0.9

                        Text {
                            id: emotionBadgeText
                            anchors.centerIn: parent
                            text: (mainModel && mainModel.emotionName) ? mainModel.emotionName : "neutral"
                            font.pixelSize: Theme.fontSizeXs
                            color: Theme.textSecondary
                        }
                    }

                    // 完整模式右上角快捷控制栏
                    Row {
                        visible: !root.isCompact
                        anchors.top: parent.top
                        anchors.right: parent.right
                        spacing: 6

                        Rectangle {
                            visible: !!(avatarLoader.item && avatarLoader.item.customModelLoaded)
                            height: 24
                            width: vrmResetText.implicitWidth + 14
                            radius: 12
                            color: vrmResetArea.containsMouse ? Theme.backgroundHover : Theme.backgroundSecondary
                            border.width: 1
                            border.color: Theme.border

                            Text {
                                id: vrmResetText
                                anchors.centerIn: parent
                                text: "2D"
                                font.pixelSize: Theme.fontSizeXs
                                color: Theme.textPrimary
                            }
                            MouseArea {
                                id: vrmResetArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: if (avatarLoader.item) avatarLoader.item.resetModel()
                            }
                        }

                        Rectangle {
                            visible: avatarLoader.status === Loader.Ready && (!mainModel || mainModel.avatarMode === "anime")
                            height: 24
                            width: vrmPickText.implicitWidth + 14
                            radius: 12
                            color: vrmPickArea.containsMouse ? Theme.backgroundHover : Theme.backgroundSecondary
                            border.width: 1
                            border.color: Theme.border

                            Text {
                                id: vrmPickText
                                anchors.centerIn: parent
                                text: "VRM"
                                font.pixelSize: Theme.fontSizeXs
                                color: Theme.textPrimary
                            }
                            MouseArea {
                                id: vrmPickArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (typeof avatarService !== "undefined" && avatarService && avatarLoader.item) {
                                        let url = avatarService.pickModelFileUrl()
                                        if (url && url.length > 0) {
                                            avatarLoader.item.loadModelUrl(url)
                                        }
                                    }
                                }
                            }
                        }

                        Rectangle {
                            height: 24
                            width: bgText.implicitWidth + 14
                            radius: 12
                            color: root.transparentBackground
                                ? Theme.primaryLight
                                : (bgArea.containsMouse ? Theme.backgroundHover : Theme.backgroundSecondary)
                            border.width: 1
                            border.color: root.transparentBackground ? Theme.primary : Theme.border

                            Text {
                                id: bgText
                                anchors.centerIn: parent
                                text: root.transparentBackground ? "Transp ✓" : "Solid"
                                font.pixelSize: Theme.fontSizeXs
                                color: root.transparentBackground ? Theme.primary : Theme.textPrimary
                            }
                            MouseArea {
                                id: bgArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: if (mainModel) mainModel.toggleTransparentMode()
                            }
                        }

                        Rectangle {
                            height: 24
                            width: pinText.implicitWidth + 14
                            radius: 12
                            color: (mainModel && mainModel.floatingMode)
                                ? Theme.primaryLight
                                : (pinArea.containsMouse ? Theme.backgroundHover : Theme.backgroundSecondary)
                            border.width: 1
                            border.color: (mainModel && mainModel.floatingMode) ? Theme.primary : Theme.border

                            Text {
                                id: pinText
                                anchors.centerIn: parent
                                text: (mainModel && mainModel.floatingMode) ? "Top ✓" : "Top"
                                font.pixelSize: Theme.fontSizeXs
                                color: (mainModel && mainModel.floatingMode) ? Theme.primary : Theme.textPrimary
                            }
                            MouseArea {
                                id: pinArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: if (mainModel) mainModel.toggleFloatingMode()
                            }
                        }

                        Rectangle {
                            height: 24
                            width: compactText.implicitWidth + 14
                            radius: 12
                            color: compactArea.containsMouse ? Theme.backgroundHover : Theme.backgroundSecondary
                            border.width: 1
                            border.color: Theme.border

                            Text {
                                id: compactText
                                anchors.centerIn: parent
                                text: "Pet"
                                font.pixelSize: Theme.fontSizeXs
                                color: Theme.textPrimary
                            }
                            MouseArea {
                                id: compactArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: if (mainModel) mainModel.toggleCompactMode()
                            }
                        }

                        Rectangle {
                            height: 24
                            width: avatarModeText.implicitWidth + 14
                            radius: 12
                            color: avatarModeArea.containsMouse ? Theme.backgroundHover : Theme.backgroundSecondary
                            border.width: 1
                            border.color: Theme.border

                            Text {
                                id: avatarModeText
                                anchors.centerIn: parent
                                text: (mainModel && mainModel.avatarMode === "emoji") ? "Anime" : "Emoji"
                                font.pixelSize: Theme.fontSizeXs
                                color: Theme.textPrimary
                            }
                            MouseArea {
                                id: avatarModeArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: if (mainModel) mainModel.toggleAvatarMode()
                            }
                        }
                    }
                }

                // 精简模式：仅状态点 + 模式名 (Idle / Listening / Speaking) + 无背景框的描边字幕文本
                ColumnLayout {
                    visible: root.isCompact
                    Layout.fillWidth: true
                    spacing: 4

                    // 状态点 + 模式文字（可拖拽）
                    Row {
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 6

                        property string st: (mainModel && mainModel.deviceState) ? mainModel.deviceState : "idle"

                        Rectangle {
                            width: 9
                            height: 9
                            radius: 4.5
                            anchors.verticalCenter: parent.verticalCenter
                            color: {
                                if (parent.st === "listening") return "#22C55E"
                                if (parent.st === "speaking") return "#3B82F6"
                                if (parent.st === "notifying") return "#F59E0B"
                                return "#CBD5E1"
                            }
                            border.width: 1
                            border.color: "#CC0F172A"
                        }

                        Text {
                            text: (mainModel && mainModel.statusText) ? mainModel.statusText : i18n.s["main.status.idle"]
                            font.pixelSize: Theme.fontSizeSm
                            font.weight: Font.Bold
                            color: "#FFFFFF"
                            style: Text.Outline
                            styleColor: "#EB0F172A"
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    // 纯描边字幕文本（无白色背景框）
                    Text {
                        Layout.fillWidth: true
                        Layout.maximumHeight: 68
                        visible: !!(mainModel && mainModel.ttsText && mainModel.ttsText.length > 0)
                        text: mainModel ? mainModel.ttsText : ""
                        font.pixelSize: Theme.fontSizeSm
                        font.weight: Font.Medium
                        color: "#FFFFFF"
                        style: Text.Outline
                        styleColor: "#EB0F172A"
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        elide: Text.ElideRight
                    }

                    Text {
                        Layout.fillWidth: true
                        visible: !!(mainModel && mainModel.mediaLine && mainModel.mediaLine.length > 0)
                        text: mainModel ? mainModel.mediaLine : ""
                        font.pixelSize: Theme.fontSizeXs
                        color: "#E2E8F0"
                        style: Text.Outline
                        styleColor: "#EB0F172A"
                        horizontalAlignment: Text.AlignHCenter
                        elide: Text.ElideRight
                    }
                }

                // 完整模式：对话 + 音乐行
                Rectangle {
                    visible: !root.isCompact
                    Layout.fillWidth: true
                    Layout.preferredHeight: 64
                    color: root.transparentBackground ? "#D9FFFFFF" : "transparent"
                    radius: root.transparentBackground ? 12 : 0
                    border.width: root.transparentBackground ? 1 : 0
                    border.color: "#26000000"

                    Column {
                        anchors.fill: parent
                        anchors.margins: Theme.spacingSm
                        spacing: Theme.spacingXs

                        Text {
                            width: parent.width
                            height: parent.height - (mediaLineText.visible ? 22 : 0)
                            text: (mainModel && mainModel.ttsText) ? mainModel.ttsText : i18n.s["main.status.idle"]
                            font.pixelSize: Theme.fontSizeSm
                            color: Theme.textSecondary
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            wrapMode: Text.WordWrap
                            elide: Text.ElideRight
                        }

                        Text {
                            id: mediaLineText
                            width: parent.width
                            visible: !!(mainModel && mainModel.mediaLine && mainModel.mediaLine.length > 0)
                            text: mainModel ? mainModel.mediaLine : ""
                            font.pixelSize: Theme.fontSizeXs
                            color: Theme.textPlaceholder
                            horizontalAlignment: Text.AlignHCenter
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }

        // 完整模式底部按钮区域
        Rectangle {
            visible: !root.isCompact
            Layout.fillWidth: true
            Layout.preferredHeight: 72
            Layout.leftMargin: root.transparentBackground ? Theme.spacingMd : 0
            Layout.rightMargin: root.transparentBackground ? Theme.spacingMd : 0
            Layout.bottomMargin: root.transparentBackground ? Theme.spacingSm : 0
            color: root.transparentBackground ? "#E6F7F8FA" : Theme.backgroundSecondary
            radius: root.transparentBackground ? 14 : 0
            border.width: root.transparentBackground ? 1 : 0
            border.color: "#26000000"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.spacingMd
                anchors.rightMargin: Theme.spacingMd
                anchors.topMargin: root.transparentBackground ? 6 : 0
                anchors.bottomMargin: root.transparentBackground ? 6 : 10
                spacing: Theme.spacingSm

                // 手动模式按钮（点击切换录音）
                Button {
                    id: manualBtn
                    Layout.preferredWidth: 100
                    Layout.fillWidth: true
                    Layout.maximumWidth: 140
                    Layout.preferredHeight: 38
                    text: (mainModel && mainModel.buttonText) ? mainModel.buttonText : i18n.s["main.button.hold_to_talk"]
                    visible: !(mainModel && mainModel.autoMode)

                    background: Rectangle {
                        color: manualBtn.pressed ? Theme.primaryPressed : (manualBtn.hovered ? Theme.primaryHover : Theme.primary)
                        radius: Theme.radiusMd
                    }

                    contentItem: Text {
                        text: manualBtn.text
                        font.pixelSize: Theme.fontSizeSm
                        color: "white"
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }

                    onClicked: if (eventBridge) eventBridge.onManualToggle()
                }

                // 自动模式按钮
                Button {
                    id: autoBtn
                    Layout.preferredWidth: 100
                    Layout.fillWidth: true
                    Layout.maximumWidth: 140
                    Layout.preferredHeight: 38
                    text: (mainModel && mainModel.buttonText) ? mainModel.buttonText : i18n.s["main.button.start_chat"]
                    visible: !!(mainModel && mainModel.autoMode)

                    background: Rectangle {
                        color: autoBtn.pressed ? Theme.primaryPressed : (autoBtn.hovered ? Theme.primaryHover : Theme.primary)
                        radius: Theme.radiusMd
                    }

                    contentItem: Text {
                        text: autoBtn.text
                        font.pixelSize: Theme.fontSizeSm
                        color: "white"
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }

                    onClicked: if (eventBridge) eventBridge.onAutoStart()
                }

                // 打断对话
                Button {
                    id: abortBtn
                    Layout.preferredWidth: 80
                    Layout.fillWidth: true
                    Layout.maximumWidth: 120
                    Layout.preferredHeight: 38
                    text: i18n.s["main.button.abort_chat"]

                    background: Rectangle {
                        color: abortBtn.pressed ? Theme.divider : (abortBtn.hovered ? Theme.backgroundHover : Theme.backgroundSecondary)
                        radius: Theme.radiusMd
                        border.width: 1
                        border.color: Theme.border
                    }

                    contentItem: Text {
                        text: abortBtn.text
                        font.pixelSize: Theme.fontSizeSm
                        color: Theme.textPrimary
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }

                    onClicked: if (eventBridge) eventBridge.onAbort()
                }

                // 输入 + 发送
                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 120
                    Layout.preferredHeight: 38
                    spacing: Theme.spacingSm

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 38
                        color: Theme.background
                        radius: Theme.radiusMd
                        border.color: textInput.activeFocus ? Theme.primary : Theme.border
                        border.width: 1

                        TextInput {
                            id: textInput
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            verticalAlignment: TextInput.AlignVCenter
                            font.pixelSize: Theme.fontSizeSm
                            color: Theme.textPrimary
                            selectByMouse: true
                            clip: true

                            Text {
                                anchors.fill: parent
                                text: i18n.s["main.input.placeholder"]
                                font: textInput.font
                                color: Theme.textPlaceholder
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                                visible: !textInput.text && !textInput.activeFocus
                            }

                            Keys.onReturnPressed: sendText()
                        }
                    }

                    Button {
                        id: sendBtn
                        Layout.preferredWidth: 64
                        Layout.maximumWidth: 88
                        Layout.preferredHeight: 38
                        text: i18n.s["common.send"]

                        background: Rectangle {
                            color: sendBtn.pressed ? Theme.primaryPressed : (sendBtn.hovered ? Theme.primaryHover : Theme.primary)
                            radius: Theme.radiusMd
                        }

                        contentItem: Text {
                            text: sendBtn.text
                            font.pixelSize: Theme.fontSizeSm
                            color: "white"
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }

                        onClicked: sendText()
                    }
                }

                // 模式切换
                Button {
                    id: modeBtn
                    Layout.preferredWidth: 80
                    Layout.fillWidth: true
                    Layout.maximumWidth: 120
                    Layout.preferredHeight: 38
                    text: (mainModel && mainModel.modeText) ? mainModel.modeText : i18n.s["main.mode.manual"]

                    background: Rectangle {
                        color: modeBtn.pressed ? Theme.divider : (modeBtn.hovered ? Theme.backgroundHover : Theme.backgroundSecondary)
                        radius: Theme.radiusMd
                        border.width: 1
                        border.color: Theme.border
                    }

                    contentItem: Text {
                        text: modeBtn.text
                        font.pixelSize: Theme.fontSizeSm
                        color: Theme.textPrimary
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }

                    onClicked: if (eventBridge) eventBridge.onAutoToggle()
                }

                // 参数设置
                Button {
                    id: settingsBtn
                    Layout.preferredWidth: 80
                    Layout.fillWidth: true
                    Layout.maximumWidth: 120
                    Layout.preferredHeight: 38
                    text: i18n.s["main.button.settings"]

                    background: Rectangle {
                        color: settingsBtn.pressed ? Theme.divider : (settingsBtn.hovered ? Theme.backgroundHover : Theme.backgroundSecondary)
                        radius: Theme.radiusMd
                        border.width: 1
                        border.color: Theme.border
                    }

                    contentItem: Text {
                        text: settingsBtn.text
                        font.pixelSize: Theme.fontSizeSm
                        color: Theme.textPrimary
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight
                    }

                    onClicked: if (eventBridge) eventBridge.onOpenSettings()
                }
            }
        }
    }

    function sendText() {
        let text = textInput.text.trim()
        if (text.length > 0 && eventBridge) {
            eventBridge.onSendText(text)
            textInput.text = ""
        }
    }
}
