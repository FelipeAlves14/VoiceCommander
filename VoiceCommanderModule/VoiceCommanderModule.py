import math
import re
import time
import unicodedata
from logging import Logger, getLogger

import qt
import slicer
from slicer.ScriptedLoadableModule import (
    ScriptedLoadableModule,
    ScriptedLoadableModuleLogic,
    ScriptedLoadableModuleTest,
    ScriptedLoadableModuleWidget,
)

LOGGER: Logger = getLogger(__name__)


class VoiceCommanderModule(ScriptedLoadableModule):
    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "Voice Commander"
        self.parent.categories = ["Manipulation"]
        self.parent.dependencies = []
        self.parent.contributors = ["Felipe Vasconcelos (IBBIC)"]
        self.parent.helpText = """
Com o módulo ativo, pressione S para digitar um comando em português.
Comandos podem girar a câmera 3D ou reorientar obliquamente os cortes axial,
coronal e sagital. Zoom está disponível em todas as visualizações, com
transições animadas sem bloquear a interface.
"""
        self.parent.acknowledgementText = """
This module was adapted from the ScriptedLoadableModule template provided by
3D Slicer.
"""


class VoiceCommanderModuleWidget(ScriptedLoadableModuleWidget):
    def __init__(self, parent=None):
        ScriptedLoadableModuleWidget.__init__(self, parent)
        self.logic = VoiceCommanderModuleLogic()
        self._hotkeyFilter = VoiceCommanderHotkeyFilter(self)
        self._hotkeyInstalled = False

    def setup(self):
        ScriptedLoadableModuleWidget.setup(self)

        ui_widget = slicer.util.loadUI(self.resourcePath("UI/VoiceCommanderModule.ui"))
        self.layout.addWidget(ui_widget)
        self.ui = slicer.util.childWidgetVariables(ui_widget)
        ui_widget.setMRMLScene(slicer.mrmlScene)

        self.ui.commandButton.connect("clicked(bool)", self.requestCommand)
        self._installHotkey()

    def enter(self):
        self._installHotkey()

    def _installHotkey(self):
        if not self._hotkeyInstalled:
            slicer.app.installEventFilter(self._hotkeyFilter)
            self._hotkeyInstalled = True

    def exit(self):
        self._removeHotkey()

    def cleanup(self):
        self._removeHotkey()
        self.logic.cancelAnimation()

    def _removeHotkey(self):
        if self._hotkeyInstalled:
            slicer.app.removeEventFilter(self._hotkeyFilter)
            self._hotkeyInstalled = False

    def requestCommand(self, checked: bool = False):
        dialog = qt.QInputDialog()
        dialog.setWindowTitle("Voice Commander")
        dialog.setLabelText(
            "Digite um comando (ex.: girar 30 graus à esquerda no axial):"
        )
        dialog.setInputMode(qt.QInputDialog.TextInput)
        if dialog.exec() != qt.QDialog.Accepted:
            return
        command_text = dialog.textValue().strip()
        if not command_text:
            self._setStatus("Nenhum comando foi informado.")
            return

        self.ui.commandTextLabel.text = f"Comando digitado: {command_text}"
        try:
            parsed_command = self.logic.parseCommand(command_text)
            self.logic.executeCommand(parsed_command, self._onCommandAnimationFinished)
        except ValueError as exc:
            self._setStatus(str(exc))
        except Exception as exc:
            LOGGER.exception("Could not execute typed command")
            self._setStatus(f"Não foi possível executar o comando: {exc}")
        else:
            self._setStatus("Executando movimento suavemente...")

    def _onCommandAnimationFinished(self, error=None):
        if error:
            self._setStatus(f"Falha durante o movimento: {error}")
        else:
            self._setStatus("Comando executado.")

    def _setStatus(self, text):
        self.ui.statusLabel.text = text


class VoiceCommanderHotkeyFilter(qt.QObject):
    def __init__(self, widget):
        qt.QObject.__init__(self)
        self.widget = widget

    def eventFilter(self, watched, event):
        blocked_modifiers = (
            qt.Qt.ControlModifier | qt.Qt.AltModifier | qt.Qt.MetaModifier
        )
        focus_widget = slicer.app.focusWidget()
        if (
            event.type() != qt.QEvent.KeyPress
            or event.key() != qt.Qt.Key_S
            or (event.modifiers() & blocked_modifiers)
            or (
                focus_widget
                and any(
                    focus_widget.inherits(widgetType)
                    for widgetType in ("QLineEdit", "QTextEdit", "QPlainTextEdit")
                )
            )
        ):
            return False

        if event.isAutoRepeat():
            return True

        self.widget.requestCommand()
        return True


class VoiceCommanderModuleLogic(ScriptedLoadableModuleLogic):
    def __init__(self):
        super().__init__(self)

        self._SLICE_VIEWS = {
            "axial": "Red",
            "coronal": "Green",
            "sagital": "Yellow",
        }
        self._animationTimer = qt.QTimer()
        self._animationTimer.connect("timeout()", self._advanceAnimation)
        self._animationStartTime = 0.0
        self._animationDuration = 0.0
        self._animationProgress = 0.0
        self._animationUpdate = None
        self._animationFinished = None

    _NUMBER_WORDS = {
        "zero": 0,
        "um": 1,
        "uma": 1,
        "dois": 2,
        "duas": 2,
        "tres": 3,
        "quatro": 4,
        "cinco": 5,
        "seis": 6,
        "sete": 7,
        "oito": 8,
        "nove": 9,
        "dez": 10,
        "onze": 11,
        "doze": 12,
        "treze": 13,
        "quatorze": 14,
        "catorze": 14,
        "quinze": 15,
        "dezesseis": 16,
        "dezessete": 17,
        "dezoito": 18,
        "dezenove": 19,
        "vinte": 20,
        "trinta": 30,
        "quarenta": 40,
        "cinquenta": 50,
        "sessenta": 60,
        "setenta": 70,
        "oitenta": 80,
        "noventa": 90,
        "cem": 100,
        "cento": 100,
        "duzentos": 200,
        "trezentos": 300,
    }

    @staticmethod
    def _normalize(text):
        normalized = unicodedata.normalize("NFD", text.lower())
        return "".join(
            character
            for character in normalized
            if unicodedata.category(character) != "Mn"
        )

    @classmethod
    def _numberFromWords(cls, words):
        total = 0
        for word in words:
            if word == "e":
                continue
            value = cls._NUMBER_WORDS.get(word)
            if value is None:
                return None
            total += value
        return total

    @classmethod
    def _degreesFromText(cls, text: str):
        tokens = text.split()
        try:
            degrees_index = tokens.index("grau")
        except ValueError:
            try:
                degrees_index = tokens.index("graus")
            except ValueError:
                return None

        for token in reversed(tokens[:degrees_index]):
            if token.isdigit():
                return int(token)

        number_words = []
        for token in reversed(tokens[:degrees_index]):
            if token == "e" or token in cls._NUMBER_WORDS:
                number_words.append(token)
            elif number_words:
                break

        if not number_words:
            return None
        number_words.reverse()
        return cls._numberFromWords(number_words)

    @classmethod
    def parseCommand(cls, transcription):
        text = cls._normalize(transcription)
        if re.search(r"\b(axial|axiais)\b", text):
            target = "axial"
        elif re.search(r"\b(coronal|coronais)\b", text):
            target = "coronal"
        elif re.search(r"\b(sagital|sagittal|sagitais)\b", text):
            target = "sagital"
        elif re.search(r"\b(3d|camera|visualizacao tridimensional)\b", text):
            target = "3d"
        else:
            raise ValueError("Indique a visualização: axial, coronal, sagital ou 3D.")

        if re.search(
            r"\b(aproximar|aproxime|aproximacao|zoom in|aumentar (?:o )?zoom|mais perto)\b",
            text,
        ):
            return {"action": "zoom", "target": target, "direction": "in"}
        if re.search(
            r"\b(afastar|afaste|distanciar|zoom out|diminuir (?:o )?zoom|mais longe)\b",
            text,
        ):
            return {"action": "zoom", "target": target, "direction": "out"}

        if not re.search(
            r"\b(girar|gire|gira|rotacionar|rotacione|rotaciona|virar|vire|vira)\b",
            text,
        ):
            raise ValueError(
                "Comando não reconhecido. Diga 'girar' ou 'aproximar/afastar'."
            )
        direction = None
        for direction_name, alternatives in (
            ("left", ("esquerda", "esquerdo")),
            ("right", ("direita", "direito")),
            ("up", ("cima", "acima")),
            ("down", ("baixo", "abaixo")),
        ):
            if any(
                re.search(rf"\b{alternative}\b", text) for alternative in alternatives
            ):
                direction = direction_name
                break
        if not direction:
            raise ValueError("Indique uma direção: esquerda, direita, cima ou baixo.")

        degrees = cls._degreesFromText(text)
        if degrees is None or degrees < 1 or degrees > 360:
            raise ValueError("Informe um ângulo entre 1 e 360 graus.")
        return {
            "action": "rotate",
            "target": target,
            "direction": direction,
            "degrees": degrees,
        }

    def executeCommand(self, command, on_finished=None):
        layout_manager = slicer.app.layoutManager()
        target = command["target"]
        update = None

        if target == "3d":
            view = layout_manager.threeDWidget(0)
            if not view:
                raise RuntimeError("A visualização 3D não está disponível.")
            camera = view.threeDView().cameraNode().GetCamera()
            if command["action"] == "zoom":
                log_zoom_factor = math.log(
                    1.2 if command["direction"] == "in" else 1.0 / 1.2
                )

                update = lambda _progress, delta: (_progress, delta):
                    camera.Dolly(math.exp(log_zoom_factor * delta))
                    view.threeDView().renderWindow().Render()

                self._startAnimation(450, update, on_finished)
            else:
                angle = command["degrees"]
                direction = command["direction"]

                def update(_progress, delta):
                    incremental_angle = angle * delta
                    if direction == "left":
                        camera.Azimuth(-incremental_angle)
                    elif direction == "right":
                        camera.Azimuth(incremental_angle)
                    elif direction == "up":
                        camera.Elevation(incremental_angle)
                    else:
                        camera.Elevation(-incremental_angle)
                    camera.OrthogonalizeViewUp()
                    view.threeDView().renderWindow().Render()

                duration = max(350, min(1200, angle * 6))
                self._startAnimation(duration, update, on_finished)
            return

        slice_widget = layout_manager.sliceWidget(self._SLICE_VIEWS[target])
        if not slice_widget:
            raise RuntimeError(f"A visualização {target} não está disponível.")
        slice_node = slice_widget.mrmlSliceNode()
        if command["action"] == "rotate":
            direction = command["direction"]
            angle = command["degrees"]

            def update(_progress, delta):
                self._rotateSlicePlane(slice_node, direction, angle * delta)

            duration = max(350, min(1200, angle * 6))
            self._startAnimation(duration, update, on_finished)
            return

        initial_field_of_view = tuple(slice_node.GetFieldOfView())
        log_zoom_factor = math.log(1.2 if command["direction"] == "out" else 1.0 / 1.2)

        def update(progress, _delta):
            factor = math.exp(log_zoom_factor * progress)
            slice_node.SetFieldOfView(
                initial_field_of_view[0] * factor,
                initial_field_of_view[1] * factor,
                initial_field_of_view[2],
            )
            slice_node.UpdateMatrices()

        self._startAnimation(450, update, on_finished)

    @staticmethod
    def _easeInOut(progress):
        if progress < 0.5:
            return 4.0 * progress**3
        return 1.0 - ((-2.0 * progress + 2.0) ** 3) / 2.0

    def _startAnimation(self, duration_ms, update, on_finished):
        if self._animationTimer.isActive():
            self._animationTimer.stop()
        self._animationStartTime = time.perf_counter()
        self._animationDuration = duration_ms / 1000.0
        self._animationProgress = 0.0
        self._animationUpdate = update
        self._animationFinished = on_finished
        self._animationTimer.start(16)

    def _advanceAnimation(self):
        linear_progress = min(
            (time.perf_counter() - self._animationStartTime) / self._animationDuration,
            1.0,
        )
        eased_progress = self._easeInOut(linear_progress)
        delta = eased_progress - self._animationProgress
        self._animationProgress = eased_progress

        try:
            self._animationUpdate(eased_progress, delta)
        except Exception as exc:
            LOGGER.exception("Animation step failed")
            self._finishAnimation(exc)
            return

        if linear_progress >= 1.0:
            self._finishAnimation()

    def _finishAnimation(self, error=None):
        self._animationTimer.stop()
        callback = self._animationFinished
        self._animationUpdate = None
        self._animationFinished = None
        if callback:
            callback(error)

    def cancelAnimation(self):
        if self._animationTimer.isActive():
            self._animationTimer.stop()
        self._animationUpdate = None
        self._animationFinished = None

    @staticmethod
    def _rotateSlicePlane(slice_node, direction, degrees):
        angle = degrees if direction in ("right", "up") else -degrees
        angle_radians = math.radians(angle)
        cosine = math.cos(angle_radians)
        sine = math.sin(angle_radians)

        if direction in ("left", "right"):
            rotation = (
                (cosine, 0.0, sine),
                (0.0, 1.0, 0.0),
                (-sine, 0.0, cosine),
            )
        else:
            rotation = (
                (1.0, 0.0, 0.0),
                (0.0, cosine, -sine),
                (0.0, sine, cosine),
            )

        slice_to_ras = slice_node.GetSliceToRAS()
        orientation = [
            [slice_to_ras.GetElement(row, column) for column in range(3)]
            for row in range(3)
        ]
        for row in range(3):
            for column in range(3):
                rotated_value = sum(
                    orientation[row][index] * rotation[index][column]
                    for index in range(3)
                )
                slice_to_ras.SetElement(row, column, rotated_value)
        slice_node.UpdateMatrices()


class VoiceCommanderModuleTest(ScriptedLoadableModuleTest):
    def runTest(self):
        self.testCommandParsing()
        self.testSlicePlaneRotation()
        self.testAnimationEasing()

    def testCommandParsing(self):
        self.assertEqual(
            VoiceCommanderModuleLogic.parseCommand(
                "girar trinta e cinco graus para a esquerda no axial"
            ),
            {
                "action": "rotate",
                "target": "axial",
                "direction": "left",
                "degrees": 35,
            },
        )
        self.assertEqual(
            VoiceCommanderModuleLogic.parseCommand(
                "girar 30 graus para cima no coronal"
            ),
            {
                "action": "rotate",
                "target": "coronal",
                "direction": "up",
                "degrees": 30,
            },
        )
        self.assertEqual(
            VoiceCommanderModuleLogic.parseCommand("girar 45 graus à direita no 3D")[
                "target"
            ],
            "3d",
        )
        self.assertEqual(
            VoiceCommanderModuleLogic.parseCommand("aproximar no axial"),
            {"action": "zoom", "target": "axial", "direction": "in"},
        )
        self.assertEqual(
            VoiceCommanderModuleLogic.parseCommand("aproximar na visualização 3D"),
            {"action": "zoom", "target": "3d", "direction": "in"},
        )
        with self.assertRaises(ValueError):
            VoiceCommanderModuleLogic.parseCommand("girar para cima no coronal")

    def testSlicePlaneRotation(self):
        class FakeMatrix:
            def __init__(self):
                self.values = [
                    [1.0, 0.0, 0.0, 2.0],
                    [0.0, 1.0, 0.0, 3.0],
                    [0.0, 0.0, 1.0, 4.0],
                    [0.0, 0.0, 0.0, 1.0],
                ]

            def get_element(self, row, column):
                return self.values[row][column]

            def set_element(self, row, column, value):
                self.values[row][column] = value

        class FakeSliceNode:
            def __init__(self):
                self.matrix = FakeMatrix()
                self.matrices_updated = False

            def get_slice_to_ras(self):
                return self.matrix

            def update_matrices(self):
                self.matrices_updated = True

        expected_normals = {
            "right": (1.0, 0.0, 0.0),
            "left": (-1.0, 0.0, 0.0),
            "up": (0.0, -1.0, 0.0),
            "down": (0.0, 1.0, 0.0),
        }
        for direction, expected_normal in expected_normals.items():
            slice_node = FakeSliceNode()
            VoiceCommanderModuleLogic._rotateSlicePlane(slice_node, direction, 90)
            for row, expected_value in enumerate(expected_normal):
                self.assertAlmostEqual(
                    slice_node.matrix.get_element(row, 2), expected_value
                )
            self.assertEqual(
                [slice_node.matrix.get_element(row, 3) for row in range(3)],
                [2.0, 3.0, 4.0],
            )
            self.assertTrue(slice_node.matrices_updated)

    def testAnimationEasing(self):
        self.assertAlmostEqual(VoiceCommanderModuleLogic._easeInOut(0.0), 0.0)
        self.assertAlmostEqual(VoiceCommanderModuleLogic._easeInOut(0.5), 0.5)
        self.assertAlmostEqual(VoiceCommanderModuleLogic._easeInOut(1.0), 1.0)
