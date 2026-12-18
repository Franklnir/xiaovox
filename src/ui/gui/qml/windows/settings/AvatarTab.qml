// Avatar & Dots Companion Settings Tab
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../theme"
import "../../controls"

ScrollView {
    id: root
    clip: true

    readonly property var presetOptions: [
        { value: "model:Rose_Female.vrm", label: "3D Female — Rose (Real VRM, CC0)" },
        { value: "model:Robert_Male.vrm", label: "3D Male — Robert (Real VRM, CC0)" },
        { value: "model:Mikel_Male.vrm", label: "3D Male — Mikel (Real VRM, CC0)" },
        { value: "model:RobotExpressive.glb", label: "3D Robot — RobotExpressive (Animated GLB, CC0)" },
        { value: "model:Observer_SciFi.vrm", label: "3D Sci-Fi — Observer (Real VRM, CC0)" },
        { value: "model:Rabbit_Mascot.vrm", label: "3D Mascot — Rabbit (Real VRM, CC0)" },
        { value: "anime_female", label: "2D Anime Female (Built-in)" },
        { value: "custom", label: "Custom Downloaded / Local 3D Model" }
    ]

    readonly property var themeOptions: [
        { value: "emerald", label: "Codex Mint", color: "#10b981" },
        { value: "cyan", label: "Electric Cyan", color: "#38bdf8" },
        { value: "violet", label: "Nebula Violet", color: "#a78bfa" },
        { value: "amber", label: "Warm Amber", color: "#f59e0b" },
        { value: "rose", label: "Coral Rose", color: "#fb7185" },
        { value: "mono", label: "Monochrome", color: "#52525b" }
    ]

    property var galleryItems: {
        try {
            return settingsModel ? JSON.parse(settingsModel.avatarGalleryJson || "[]") : []
        } catch (e) {
            return []
        }
    }

    ColumnLayout {
        width: root.availableWidth
        spacing: Theme.spacingLg

        Text {
            text: "Avatar & Dots Companion"
            font.pixelSize: Theme.fontSizeXl
            font.weight: Font.DemiBold
            color: Theme.textPrimary
        }

        // Character & Dots Preset
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingMd

            Text {
                text: "Character & Dots Style"
                font.pixelSize: Theme.fontSizeMd
                font.weight: Font.Medium
                color: Theme.textSecondary
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 2
                rowSpacing: Theme.spacingMd
                columnSpacing: Theme.spacingLg

                Text {
                    text: "Companion Preset"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 130
                }

                XComboBox {
                    id: presetCombo
                    Layout.fillWidth: true
                    textRole: "label"
                    model: root.presetOptions
                    currentIndex: {
                        var cur = settingsModel ? settingsModel.avatarPreset : "anime_female"
                        for (var i = 0; i < root.presetOptions.length; i++) {
                            if (root.presetOptions[i].value === cur) return i
                        }
                        return 0
                    }
                    onActivated: function(idx) {
                        if (settingsModel && idx >= 0 && idx < root.presetOptions.length) {
                            settingsModel.avatarPreset = root.presetOptions[idx].value
                        }
                    }
                    font.pixelSize: Theme.fontSizeSm
                }

                Text {
                    text: "Dots Color Theme"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 130
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: 8

                    Repeater {
                        model: root.themeOptions
                        delegate: Rectangle {
                            property bool isSelected: settingsModel && settingsModel.dotsTheme === modelData.value
                            height: 30
                            width: themeRow.implicitWidth + 20
                            radius: 15
                            color: isSelected ? Theme.primaryLight : Theme.backgroundSecondary
                            border.color: isSelected ? Theme.primary : Theme.border
                            border.width: isSelected ? 1.5 : 1

                            RowLayout {
                                id: themeRow
                                anchors.centerIn: parent
                                spacing: 6

                                Rectangle {
                                    width: 10
                                    height: 10
                                    radius: 5
                                    color: modelData.color
                                }

                                Text {
                                    text: modelData.label
                                    font.pixelSize: Theme.fontSizeXs
                                    color: isSelected ? Theme.primary : Theme.textPrimary
                                }
                            }

                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    if (settingsModel) settingsModel.dotsTheme = modelData.value
                                }
                            }
                        }
                    }
                }

                Text {
                    text: "Companion Size"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 130
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingMd

                    Slider {
                        id: sizeSlider
                        Layout.fillWidth: true
                        from: 200
                        to: 520
                        stepSize: 10
                        value: settingsModel ? settingsModel.avatarWidgetSize : 320
                        onMoved: if (settingsModel) settingsModel.avatarWidgetSize = Math.round(value)
                    }

                    Text {
                        text: Math.round(sizeSlider.value) + " px"
                        font.pixelSize: Theme.fontSizeSm
                        color: Theme.textPrimary
                        Layout.preferredWidth: 52
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.divider }

        // Window Behavior
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingSm

            Text {
                text: "Desktop Window Behavior"
                font.pixelSize: Theme.fontSizeMd
                font.weight: Font.Medium
                color: Theme.textSecondary
            }

            RowLayout {
                Layout.fillWidth: true
                Text { text: "Transparent Background"; font.pixelSize: Theme.fontSizeSm; color: Theme.textSecondary }
                Item { Layout.fillWidth: true }
                XSwitch {
                    checked: settingsModel ? settingsModel.avatarTransparentBg : true
                    onToggled: if (settingsModel) settingsModel.avatarTransparentBg = checked
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Text { text: "Always-on-Top Floating Window"; font.pixelSize: Theme.fontSizeSm; color: Theme.textSecondary }
                Item { Layout.fillWidth: true }
                XSwitch {
                    checked: settingsModel ? settingsModel.avatarFloatingMode : true
                    onToggled: if (settingsModel) settingsModel.avatarFloatingMode = checked
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Text { text: "Compact Companion Frame"; font.pixelSize: Theme.fontSizeSm; color: Theme.textSecondary }
                Item { Layout.fillWidth: true }
                XSwitch {
                    checked: settingsModel ? settingsModel.avatarCompactMode : true
                    onToggled: if (settingsModel) settingsModel.avatarCompactMode = checked
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.divider }

        // Free 3D CC0 Gallery & Custom Model
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingMd

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: "Free 3D Avatar Gallery (CC0 — VRM & GLB)"
                    font.pixelSize: Theme.fontSizeMd
                    font.weight: Font.Medium
                    color: Theme.textSecondary
                }
                Item { Layout.fillWidth: true }
                Button {
                    text: settingsModel && settingsModel.avatarGalleryLoading ? "Loading..." : "Load CC0 Catalog"
                    enabled: !(settingsModel && settingsModel.avatarGalleryLoading)
                    onClicked: if (settingsModel) settingsModel.fetchCc0AvatarGallery()
                }
                Button {
                    text: "Browse 4,200+ Web"
                    onClicked: if (settingsModel) settingsModel.openAvatarGalleryWebsite()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingSm

                TextField {
                    Layout.fillWidth: true
                    readOnly: true
                    text: settingsModel ? settingsModel.avatarCustomModelUrl : ""
                    placeholderText: "Optional custom .vrm, .glb, or Live2D .model3.json"
                    font.pixelSize: Theme.fontSizeXs
                    background: Rectangle { radius: Theme.radiusSm; color: Theme.backgroundSecondary }
                }

                Button {
                    text: "Browse..."
                    onClicked: if (settingsModel) settingsModel.browseLocalAvatarModel()
                }

                Button {
                    text: "Clear"
                    enabled: settingsModel && settingsModel.avatarCustomModelUrl.length > 0
                    onClicked: if (settingsModel) settingsModel.clearCustomAvatarModel()
                }
            }

            Rectangle {
                Layout.fillWidth: true
                visible: !!(settingsModel && settingsModel.avatarDownloadStatus && settingsModel.avatarDownloadStatus.length > 0)
                implicitHeight: dlStatusText.implicitHeight + 16
                radius: Theme.radiusSm
                color: (settingsModel && !settingsModel.avatarDownloadOk) ? "#3B1A1F" : "#123228"
                border.color: (settingsModel && !settingsModel.avatarDownloadOk) ? "#EF4444" : "#10B981"
                border.width: 1

                Text {
                    id: dlStatusText
                    anchors.fill: parent
                    anchors.margins: 8
                    text: settingsModel ? settingsModel.avatarDownloadStatus : ""
                    font.pixelSize: Theme.fontSizeXs
                    color: (settingsModel && !settingsModel.avatarDownloadOk) ? "#FCA5A5" : "#A7F3D0"
                    wrapMode: Text.WordWrap
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 6

                Repeater {
                    model: root.galleryItems
                    delegate: Rectangle {
                        Layout.fillWidth: true
                        height: 48
                        radius: Theme.radiusSm
                        color: Theme.backgroundSecondary
                        border.color: Theme.border
                        border.width: 1

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 12
                            anchors.rightMargin: 12
                            spacing: 10

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text {
                                    text: modelData.name || ""
                                    font.pixelSize: Theme.fontSizeSm
                                    font.weight: Font.Medium
                                    color: Theme.textPrimary
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                                Text {
                                    text: (modelData.category || "") + " · " + (modelData.license || "CC0")
                                    font.pixelSize: Theme.fontSizeXs
                                    color: Theme.textPlaceholder
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }

                            Button {
                                text: modelData.downloading ? "Downloading..." : (modelData.installed ? "Installed ✓ (Use)" : "Download")
                                enabled: !modelData.downloading
                                onClicked: {
                                    if (settingsModel) settingsModel.downloadCc0Model(modelData.url, modelData.filename)
                                }
                            }
                        }
                    }
                }
            }
        }

        Item { Layout.fillHeight: true }
    }
}
