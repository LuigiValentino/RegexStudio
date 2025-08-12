import re
import csv
import json
import time
import webbrowser
import exrex
import requests
from urllib.parse import quote, urlparse, parse_qs
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QTabWidget,
    QLabel, QLineEdit, QTextEdit, QPushButton, QFileDialog,
    QCheckBox, QGroupBox, QListWidget, QSplitter, QComboBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QStyleFactory, QSizePolicy,
    QToolBar, QAction, QStatusBar, QCompleter, QInputDialog, QDialog
)
from PyQt5.QtCore import Qt, QRegExp, QSize, QTimer, QSettings, QStringListModel
from PyQt5.QtGui import (
    QTextCursor, QColor, QTextCharFormat, QFont, QSyntaxHighlighter, 
    QIcon, QKeySequence, QPalette
)
from PyQt5.QtWidgets import QShortcut
from PyQt5 import QtWidgets, QtGui
import sys
import os
import ctypes


ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("com.miempresa.RegexStudio")

if getattr(sys, 'frozen', False):
    basedir = sys._MEIPASS
else:
    basedir = os.path.dirname(os.path.abspath(__file__))
icon_path = os.path.join(basedir, 'icon.ico')


class RegexHighlighter(QSyntaxHighlighter):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rules = []
        self._init_rules()
    
    def _init_rules(self):
        meta_format = QTextCharFormat()
        meta_format.setForeground(QColor("#D35400"))
        meta_format.setFontWeight(QFont.Bold)
        self.rules.append((QRegExp(r"[\.\^\$\*\+\?\{\}\[\]\\\|\(\)]"), meta_format))
        
        escape_format = QTextCharFormat()
        escape_format.setForeground(QColor("#2980B9"))
        patterns = [
            r"\\[dDwWsSbB]", 
            r"\\[0-7]{1,3}", 
            r"\\x[0-9A-Fa-f]{1,2}", 
            r"\\[pP]\{[a-zA-Z]+\}"
        ]
        for pattern in patterns:
            self.rules.append((QRegExp(pattern), escape_format))
        
        class_format = QTextCharFormat()
        class_format.setForeground(QColor("#8E44AD"))
        self.rules.append((QRegExp(r"\[.*?\]"), class_format))
        
        group_format = QTextCharFormat()
        group_format.setForeground(QColor("#27AE60"))
        self.rules.append((QRegExp(r"\(\?[imsux]*:.*?\)"), group_format))
        
        quantifier_format = QTextCharFormat()
        quantifier_format.setForeground(QColor("#E67E22"))
        quantifier_format.setFontWeight(QFont.Bold)
        self.rules.append((QRegExp(r"\{[0-9,]+\}"), quantifier_format))
        self.rules.append((QRegExp(r"[*+?]"), quantifier_format))
        
        comment_format = QTextCharFormat()
        comment_format.setForeground(QColor("#7F8C8D"))
        self.rules.append((QRegExp(r"#.*"), comment_format))

    def highlightBlock(self, text):
        for pattern, fmt in self.rules:
            expression = pattern
            index = expression.indexIn(text)
            while index >= 0:
                length = expression.matchedLength()
                self.setFormat(index, length, fmt)
                index = expression.indexIn(text, index + length)


class RegexEditor(QMainWindow):
    DANGEROUS_PATTERNS = [
        re.compile(r'\(\w+[\*\+]\w+\)[\*\+]'),
        re.compile(r'\(\w+[\*\+].*\)[\*\+]'),
        re.compile(r'\(\w{2,}[\*\+]\)[\*\+]'),
        re.compile(r'\(\..*\)[\*\+][\*\+]'),
        re.compile(r'\(\w+\|\w+\)[\*\+]'),
        re.compile(r'\(\w+\){2,}[\*\+]')
    ]
    
    BASE_COLORS = [
        QColor("#FFF9C4"),
        QColor("#C8E6C9"),
        QColor("#BBDEFB"),
        QColor("#E1BEE7"),
        QColor("#FFCCBC")
    ]

    def __init__(self, icon_path):
        super().__init__()
        self.setWindowTitle("RegexStudio")
        self.setGeometry(500, 200, 1200, 800)
        
        # Establecer el icono de la ventana
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        
        self._setup_ui()
        self._setup_timers()
        self._load_history()
        self._insert_example()

    def _setup_ui(self):
        QApplication.setStyle(QStyleFactory.create("Fusion"))
        self._apply_custom_theme()
        
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)
        
        self._create_toolbar()
        
        main_splitter = QSplitter(Qt.Horizontal)
        main_splitter.setHandleWidth(8)
        main_layout.addWidget(main_splitter)
        
        left_panel = self._create_left_panel()
        main_splitter.addWidget(left_panel)
        
        right_panel = self._create_right_panel()
        main_splitter.addWidget(right_panel)
        main_splitter.setSizes([600, 600])
        
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_label = QLabel("Listo para validar expresiones regulares")
        self.status_bar.addWidget(self.status_label)
        
        self.status_bar.setStyleSheet("""
            QStatusBar {
                background-color: #f8f9fa;
                color: #495057;
                border-top: 1px solid #D48F3F;
                padding: 2px;
            }
            QStatusBar QLabel {
                color: #495057;
            }
        """)

    def _create_left_panel(self):
        left_panel = QWidget()
        layout = QVBoxLayout(left_panel)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(8)
        
        regex_group = QGroupBox("Expresión Regular")
        regex_layout = QVBoxLayout(regex_group)
        self._setup_regex_controls(regex_layout)
        layout.addWidget(regex_group)
        
        test_group = QGroupBox("Texto de Prueba")
        test_layout = QVBoxLayout(test_group)
        self._setup_test_controls(test_layout)
        layout.addWidget(test_group)
        
        self._setup_additional_controls(layout)
        
        return left_panel

    def _setup_regex_controls(self, layout):
        history_layout = QHBoxLayout()
        history_layout.addWidget(QLabel("Historial:"))
        
        self.history_combo = QComboBox()
        self.history_combo.setMinimumWidth(200)
        self.history_combo.setEditable(True)
        self.history_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.history_combo.currentTextChanged.connect(self._load_from_history)
        
        self.history_completer = QCompleter()
        self.history_combo.setCompleter(self.history_completer)
        self.history_combo.lineEdit().textEdited.connect(self._filter_history)
        
        history_layout.addWidget(self.history_combo)
        
        self.clear_history_btn = QPushButton("Limpiar")
        self.clear_history_btn.setMaximumWidth(80)
        self.clear_history_btn.clicked.connect(self._clear_history)
        history_layout.addWidget(self.clear_history_btn)
        
        self.regex_input = QTextEdit()
        self.regex_input.setPlaceholderText("Ingrese su expresión regular aquí...")
        self.regex_input.setFont(QFont("Consolas", 11))
        self.regex_input.setMinimumHeight(100)
        self.regex_highlighter = RegexHighlighter(self.regex_input.document())
        
        self.clear_regex_btn = QPushButton("Limpiar Regex")
        self.clear_regex_btn.setMaximumWidth(120)
        self.clear_regex_btn.clicked.connect(self.regex_input.clear)
        history_layout.addWidget(self.clear_regex_btn)
        
        layout.addLayout(history_layout)
        layout.addWidget(self.regex_input)
        
        flags_layout = QHBoxLayout()
        flags_layout.addWidget(QLabel("Flags:"))
        
        self.flag_ignore_case = QCheckBox("IGNORECASE (i)")
        self.flag_multiline = QCheckBox("MULTILINE (m)")
        self.flag_dotall = QCheckBox("DOTALL (s)")
        self.flag_verbose = QCheckBox("VERBOSE (x)")
        
        flags_layout.addWidget(self.flag_ignore_case)
        flags_layout.addWidget(self.flag_multiline)
        flags_layout.addWidget(self.flag_dotall)
        flags_layout.addWidget(self.flag_verbose)
        flags_layout.addStretch()
        
        layout.addLayout(flags_layout)

    def _setup_test_controls(self, layout):
        buttons_layout = QHBoxLayout()
        self.load_text_btn = QPushButton("Abrir Texto...")
        self.load_text_btn.setIcon(QIcon.fromTheme("document-open"))
        self.load_text_btn.clicked.connect(self._load_test_text)
        
        self.save_text_btn = QPushButton("Guardar Texto...")
        self.save_text_btn.setIcon(QIcon.fromTheme("document-save"))
        self.save_text_btn.clicked.connect(self._save_test_text)
        
        self.batch_csv_btn = QPushButton("Probar CSV...")
        self.batch_csv_btn.setIcon(QIcon.fromTheme("document-import"))
        self.batch_csv_btn.clicked.connect(self._run_batch_csv)
        
        buttons_layout.addWidget(self.load_text_btn)
        buttons_layout.addWidget(self.save_text_btn)
        buttons_layout.addWidget(self.batch_csv_btn)
        buttons_layout.addStretch()
        layout.addLayout(buttons_layout)
        
        self.test_text = QTextEdit()
        self.test_text.setPlaceholderText("Ingrese texto para probar la expresión regular...")
        self.test_text.setFont(QFont("Consolas", 11))
        self.test_text.setMinimumHeight(200)
        layout.addWidget(self.test_text)

    def _setup_additional_controls(self, layout):
        auto_exec_layout = QHBoxLayout()
        self.auto_exec_check = QCheckBox("Auto-ejecutar al escribir (300 ms)")
        self.auto_exec_check.setChecked(True)
        auto_exec_layout.addWidget(self.auto_exec_check)
        auto_exec_layout.addStretch()
        layout.addLayout(auto_exec_layout)
        
        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(8)
        
        self.test_button = QPushButton("Probar Regex")
        self.test_button.setIcon(QIcon.fromTheme("system-run"))
        self.test_button.setMinimumHeight(35)
        self.test_button.clicked.connect(self._test_regex)
        
        self.example_button = QPushButton("Ejemplo")
        self.example_button.setIcon(QIcon.fromTheme("edit-copy"))
        self.example_button.setMinimumHeight(35)
        self.example_button.clicked.connect(self._insert_example)
        
        self.generate_example_btn = QPushButton("Generar Ejemplos")
        self.generate_example_btn.setIcon(QIcon.fromTheme("document-new"))
        self.generate_example_btn.setMinimumHeight(35)
        self.generate_example_btn.clicked.connect(self._generate_examples)
        
        self.clear_button = QPushButton("Limpiar Todo")
        self.clear_button.setIcon(QIcon.fromTheme("edit-clear"))
        self.clear_button.setMinimumHeight(35)
        self.clear_button.clicked.connect(self._clear_all)
        
        self.save_project_btn = QPushButton("Guardar Proyecto")
        self.save_project_btn.setIcon(QIcon.fromTheme("document-save"))
        self.save_project_btn.setMinimumHeight(35)
        self.save_project_btn.clicked.connect(self._save_project)
        
        self.load_project_btn = QPushButton("Cargar Proyecto")
        self.load_project_btn.setIcon(QIcon.fromTheme("document-open"))
        self.load_project_btn.setMinimumHeight(35)
        self.load_project_btn.clicked.connect(self._load_project)
        
        buttons_layout.addWidget(self.test_button)
        buttons_layout.addWidget(self.example_button)
        buttons_layout.addWidget(self.generate_example_btn)
        buttons_layout.addWidget(self.clear_button)
        buttons_layout.addStretch(1)
        buttons_layout.addWidget(self.save_project_btn)
        buttons_layout.addWidget(self.load_project_btn)
        layout.addLayout(buttons_layout)
        
        regex101_layout = QHBoxLayout()
        self.regex101_button = QPushButton("Abrir en Regex101.com")
        self.regex101_button.setIcon(QIcon.fromTheme("internet-web-browser"))
        self.regex101_button.clicked.connect(self._open_in_regex101)
        regex101_layout.addWidget(self.regex101_button)
        regex101_layout.addStretch()
        layout.addLayout(regex101_layout)

    def _create_right_panel(self):
        right_panel = QTabWidget()
        right_panel.setTabPosition(QTabWidget.South)
        right_panel.setStyleSheet("""
            QTabWidget::pane { 
                border: 1px solid #dee2e6; 
                border-top: none;
                border-radius: 0 0 4px 4px;
            }
            QTabBar::tab { 
                background: #e9ecef; 
                padding: 4px 8px; 
                border: 0.2px solid #dee2e6; 
                border-bottom: none;
                margin-right: 5px;
                font-weight: 500;
                color: #495057;
            }
            QTabBar::tab:selected { 
                background: #d1d1d1; 
            }
            QTabBar::tab:hover { background: #e9ecef; }
        """)
        
        results_tab = self._create_results_tab()
        right_panel.addTab(results_tab, "Resultados")
        
        snippets_tab = self._create_snippets_tab()
        right_panel.addTab(snippets_tab, "Snippets")
        
        comparison_tab = self._create_comparison_tab()
        right_panel.addTab(comparison_tab, "Comparar")
        
        help_tab = QTextEdit()
        help_tab.setReadOnly(True)
        help_tab.setHtml(self._get_help_html())
        help_tab.setStyleSheet("background-color: #ffffff; color: #495057; padding: 10px;")
        right_panel.addTab(help_tab, "Ayuda")
        
        return right_panel

    def _create_results_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(5, 5, 5, 5)
        
        results_header = QLabel("Resultados Detallados:")
        results_header.setStyleSheet("font-weight: bold; font-size: 12pt; color: #495057;")
        layout.addWidget(results_header)
        
        perf_layout = QHBoxLayout()
        perf_layout.addWidget(QLabel("Tiempo de ejecución:"))
        self.perf_time_label = QLabel("0 ms")
        self.perf_time_label.setStyleSheet("font-weight: bold; color: #D35400;")
        perf_layout.addWidget(self.perf_time_label)
        perf_layout.addStretch()
        perf_layout.addWidget(QLabel("Advertencias:"))
        self.warning_label = QLabel("")
        self.warning_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        perf_layout.addWidget(self.warning_label)
        layout.addLayout(perf_layout)
        
        stats_layout = QHBoxLayout()
        stats_layout.addWidget(QLabel("Estadísticas:"))
        self.stats_label = QLabel("Longitud: - | Cubierto: -")
        self.stats_label.setStyleSheet("font-weight: bold; color: #2980B9;")
        stats_layout.addWidget(self.stats_label)
        stats_layout.addStretch()
        layout.addLayout(stats_layout)
        
        splitter = QSplitter(Qt.Vertical)
        
        self.results_table = QTableWidget()
        self.results_table.setColumnCount(4)
        self.results_table.setHorizontalHeaderLabels(["#", "Coincidencia", "Posición", "Grupos"])
        self.results_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.results_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.results_table.verticalHeader().setVisible(False)
        self.results_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.results_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.results_table.cellDoubleClicked.connect(self._navigate_to_match)
        self.results_table.itemSelectionChanged.connect(self._show_group_details)
        splitter.addWidget(self.results_table)
        
        group_detail_group = QGroupBox("Detalles de Grupos")
        group_layout = QVBoxLayout(group_detail_group)
        self.group_detail = QTextEdit()
        self.group_detail.setReadOnly(True)
        self.group_detail.setPlaceholderText("Seleccione un match para ver los grupos...")
        group_layout.addWidget(self.group_detail)
        splitter.addWidget(group_detail_group)
        splitter.setSizes([400, 150])
        
        layout.addWidget(splitter)
        
        export_layout = QHBoxLayout()
        export_layout.setSpacing(8)
        
        self.export_regex_button = QPushButton("Exportar Regex")
        self.export_regex_button.setIcon(QIcon.fromTheme("text-x-generic"))
        self.export_regex_button.clicked.connect(self._export_regex)
        
        self.export_results_button = QPushButton("Exportar Resultados")
        self.export_results_button.setIcon(QIcon.fromTheme("document-save-as"))
        self.export_results_button.clicked.connect(self._export_results)
        
        self.export_html_button = QPushButton("Exportar HTML")
        self.export_html_button.setIcon(QIcon.fromTheme("text-html"))
        self.export_html_button.clicked.connect(self._export_html)
        
        export_layout.addWidget(self.export_regex_button)
        export_layout.addWidget(self.export_results_button)
        export_layout.addWidget(self.export_html_button)
        layout.addLayout(export_layout)
        
        return tab

    def _create_snippets_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(5, 5, 5, 5)
        
        snippets_header = QLabel("Snippets disponibles:")
        snippets_header.setStyleSheet("font-weight: bold; font-size: 12pt; color: #495057;")
        layout.addWidget(snippets_header)
        
        snippets_info = QLabel("Doble clic para insertar en el editor de regex")
        snippets_info.setStyleSheet("font-style: italic; color: #6c757d;")
        layout.addWidget(snippets_info)
        
        category_layout = QHBoxLayout()
        category_layout.addWidget(QLabel("Categorías:"))
        self.category_combo = QComboBox()
        self.category_combo.addItems(["Todos", "Correos", "Fechas", "Web", "Datos", "Personalizados"])
        self.category_combo.currentIndexChanged.connect(self._filter_snippets)
        category_layout.addWidget(self.category_combo)
        category_layout.addStretch()
        layout.addLayout(category_layout)
        
        self.snippets_list = QListWidget()
        self.snippets_list.itemDoubleClicked.connect(self._insert_snippet)
        layout.addWidget(self.snippets_list)
        
        self.snippets = [
            {"name": "Correo electrónico", "pattern": r"[\w\.-]+@[\w\.-]+", "category": "Correos"},
            {"name": "URL", "pattern": r"https?://[^\s]+", "category": "Web"},
            {"name": "Teléfono", "pattern": r"\d{3}[-\s]?\d{3}[-\s]?\d{4}", "category": "Datos"},
            {"name": "Dirección IP", "pattern": r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", "category": "Web"},
            {"name": "Fecha (YYYY-MM-DD)", "pattern": r"\d{4}-\d{2}-\d{2}", "category": "Fechas"},
            {"name": "Hora (HH:MM)", "pattern": r"[0-2][0-9]:[0-5][0-9]", "category": "Fechas"},
            {"name": "Código postal", "pattern": r"\d{5}(-\d{4})?", "category": "Datos"},
            {"name": "Etiquetas HTML", "pattern": r"<[^>]+>", "category": "Web"},
            {"name": "Números", "pattern": r"\d+", "category": "Datos"},
            {"name": "Palabras", "pattern": r"\b\w+\b", "category": "Datos"},
            {"name": "Espacios", "pattern": r"\s+", "category": "Datos"},
            {"name": "Grupos de captura", "pattern": r"(\b\w+\b)\s+(\d+)", "category": "Datos"}
        ]
        self._filter_snippets()
        
        custom_layout = QHBoxLayout()
        custom_layout.setSpacing(8)
        
        self.custom_snippet_name = QLineEdit()
        self.custom_snippet_name.setPlaceholderText("Nombre del snippet...")
        custom_layout.addWidget(self.custom_snippet_name)
        
        self.custom_snippet_input = QLineEdit()
        self.custom_snippet_input.setPlaceholderText("Patrón regex...")
        custom_layout.addWidget(self.custom_snippet_input)
        
        self.add_snippet_button = QPushButton("Añadir")
        self.add_snippet_button.setIcon(QIcon.fromTheme("list-add"))
        self.add_snippet_button.clicked.connect(self._add_custom_snippet)
        custom_layout.addWidget(self.add_snippet_button)
        layout.addLayout(custom_layout)
        
        return tab

    def _create_comparison_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(5, 5, 5, 5)
        
        comparison_header = QLabel("Comparador de Patrones:")
        comparison_header.setStyleSheet("font-weight: bold; font-size: 12pt; color: #495057;")
        layout.addWidget(comparison_header)
        
        patterns_layout = QHBoxLayout()
        
        pattern1_group = QGroupBox("Patrón 1")
        pattern1_layout = QVBoxLayout(pattern1_group)
        self.pattern1_input = QTextEdit()
        self.pattern1_input.setPlaceholderText("Primer patrón regex...")
        self.pattern1_input.setFont(QFont("Consolas", 11))
        pattern1_layout.addWidget(self.pattern1_input)
        patterns_layout.addWidget(pattern1_group)
        
        pattern2_group = QGroupBox("Patrón 2")
        pattern2_layout = QVBoxLayout(pattern2_group)
        self.pattern2_input = QTextEdit()
        self.pattern2_input.setPlaceholderText("Segundo patrón regex...")
        self.pattern2_input.setFont(QFont("Consolas", 11))
        pattern2_layout.addWidget(self.pattern2_input)
        patterns_layout.addWidget(pattern2_group)
        
        layout.addLayout(patterns_layout)
        
        compare_button = QPushButton("Comparar Patrones")
        compare_button.setIcon(QIcon.fromTheme("edit-find"))
        compare_button.clicked.connect(self._compare_patterns)
        layout.addWidget(compare_button)
        
        self.comparison_table = QTableWidget()
        self.comparison_table.setColumnCount(5)
        self.comparison_table.setHorizontalHeaderLabels(["#", "Coincidencia", "Posición", "Patrón 1", "Patrón 2"])
        self.comparison_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.comparison_table.verticalHeader().setVisible(False)
        self.comparison_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.comparison_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        layout.addWidget(self.comparison_table)
        
        return tab

    def _setup_timers(self):
        self.regex_timer = QTimer()
        self.regex_timer.setInterval(300)
        self.regex_timer.setSingleShot(True)
        self.regex_timer.timeout.connect(self._test_regex)
        
        self.text_timer = QTimer()
        self.text_timer.setInterval(300)
        self.text_timer.setSingleShot(True)
        self.text_timer.timeout.connect(self._test_regex)
        
        self.regex_input.textChanged.connect(self._on_regex_text_changed)
        self.test_text.textChanged.connect(self._on_test_text_changed)

    def _create_toolbar(self):
        toolbar = QToolBar("Barra de Herramientas")
        toolbar.setIconSize(QSize(24, 24))
        self.addToolBar(Qt.TopToolBarArea, toolbar)
        
        actions = [
            ("system-run", "Probar Regex", self._test_regex),
            ("edit-clear", "Limpiar Todo", self._clear_all),
            ("edit-copy", "Insertar Ejemplo", self._insert_example),
            ("document-new", "Generar Ejemplos", self._generate_examples),
            ("document-save", "Guardar Proyecto", self._save_project),
            ("document-open", "Cargar Proyecto", self._load_project),
            ("document-import", "Probar CSV", self._run_batch_csv),
            ("format-fill-color", "Resaltar zonas sin match", self._highlight_gaps),
            ("help-contents", "Ayuda", lambda: self.centralWidget().findChild(QTabWidget).setCurrentIndex(3))
        ]
        
        for icon, text, handler in actions:
            action = QAction(QIcon.fromTheme(icon), text, self)
            action.triggered.connect(handler)
            toolbar.addAction(action)
            if text == "Probar CSV":
                toolbar.addSeparator()

    def _apply_custom_theme(self):
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor("#ffffff"))
        palette.setColor(QPalette.WindowText, QColor("#495057"))
        palette.setColor(QPalette.Base, QColor("#ffffff"))
        palette.setColor(QPalette.AlternateBase, QColor("#f8f9fa"))
        palette.setColor(QPalette.ToolTipBase, QColor("#ffffff"))
        palette.setColor(QPalette.ToolTipText, QColor("#495057"))
        palette.setColor(QPalette.Text, QColor("#495057"))
        palette.setColor(QPalette.Button, QColor("#e9ecef"))
        palette.setColor(QPalette.ButtonText, QColor("#495057"))
        palette.setColor(QPalette.BrightText, Qt.red)
        palette.setColor(QPalette.Link, QColor("#2980B9"))
        palette.setColor(QPalette.Highlight, QColor("#D48F3F"))
        palette.setColor(QPalette.HighlightedText, Qt.white)
        self.setPalette(palette)
        
        self.setStyleSheet("""
            QWidget {
                font-family: 'Segoe UI', Arial, sans-serif;
                font-size: 10pt;
            }
            QMainWindow {
                background-color: #f8f9fa;
            }
            QGroupBox {
                background-color: #ffffff;
                border: 1px solid #dee2e6;
                border-radius: 6px;
                margin-top: 1em;
                padding-top: 15px;
                padding-bottom: 10px;
                font-weight: bold;
                color: #495057;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                padding: 0 5px;
                background-color: #ffffff;
            }
            QPushButton {
                background-color: #e9ecef;
                border: 1px solid #dee2e6;
                border-radius: 4px;
                padding: 6px 12px;
                color: #495057;
                font-weight: 500;
            }
            QPushButton:hover {
                background-color: #dee2e6;
                border: 1px solid #ced4da;
            }
            QPushButton:pressed {
                background-color: #d1d5da;
            }
            QPushButton:focus {
                border: 1px solid #D48F3F;
            }
            QTextEdit, QLineEdit, QListWidget, QComboBox, QTableWidget {
                border: 1px solid #dee2e6;
                border-radius: 4px;
                padding: 5px;
                background-color: #ffffff;
                color: #495057;
                selection-background-color: #D48F3F;
                selection-color: #ffffff;
            }
            QTextEdit:focus, QLineEdit:focus, QComboBox:focus {
                border: 1px solid #D48F3F;
            }
            QTableWidget {
                gridline-color: #dee2e6;
                alternate-background-color: #f8f9fa;
            }
            QHeaderView::section {
                background-color: #e9ecef;
                padding: 6px;
                border: 1px solid #dee2e6;
                font-weight: bold;
                color: #495057;
            }
            QListWidget::item:selected {
                background-color: #D48F3F;
                color: #ffffff;
            }
            QCheckBox {
                spacing: 5px;
                color: #495057;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                background-color: #ffffff;
                border: 1px solid #ced4da;
                border-radius: 3px;
            }
            QCheckBox::indicator:checked {
                background-color: #D48F3F;
                border: 1px solid #c47d2f;
            }
            QLabel {
                color: #495057;
            }
            #clearHistoryBtn {
                background-color: #ff6b6b;
                color: #ffffff;
                border: 1px solid #ff5252;
            }
            #clearHistoryBtn:hover { background-color: #ff5252; }
            #clearHistoryBtn:pressed { background-color: #e04a4a; }
        """)

    def _get_flags(self):
        flags = 0
        if self.flag_ignore_case.isChecked(): flags |= re.IGNORECASE
        if self.flag_multiline.isChecked(): flags |= re.MULTILINE
        if self.flag_dotall.isChecked(): flags |= re.DOTALL
        if self.flag_verbose.isChecked(): flags |= re.VERBOSE
        return flags

    def _test_regex(self):
        regex_pattern = self.regex_input.toPlainText().strip()
        text = self.test_text.toPlainText()
        
        if not regex_pattern:
            self._show_status("Error: No hay expresión regular", True)
            return
        
        self._update_history(regex_pattern)
        
        flags = self._get_flags()
        
        try:
            start_time = time.perf_counter()
            regex = re.compile(regex_pattern, flags)
            matches = list(regex.finditer(text))
            elapsed = (time.perf_counter() - start_time) * 1000
            
            self._display_results(matches, elapsed, text)
            
        except re.error as e:
            self._handle_regex_error(e)

    def _display_results(self, matches, elapsed, text):
        self.results_table.setRowCount(0)
        self.perf_time_label.setText(f"{elapsed:.2f} ms")
        self.warning_label.setText("")
        
        if not matches:
            self._show_status("0 coincidencias encontradas")
            self._clear_highlights()
            self.stats_label.setText("Longitud: - | Cubierto: -")
            return
        
        self._highlight_matches(text, matches)
        self._populate_results_table(matches)
        self._update_statistics(matches, text)
        
        if elapsed > 100:
            self.warning_label.setText("Rendimiento bajo")
        if any(p.search(self.regex_input.toPlainText()) for p in self.DANGEROUS_PATTERNS):
            self.warning_label.setText("Posible backtracking catastrófico")

    def _populate_results_table(self, matches):
        self.results_table.setRowCount(len(matches))
        
        for i, match in enumerate(matches):
            self.results_table.setItem(i, 0, QTableWidgetItem(str(i+1)))
            self.results_table.setItem(i, 1, QTableWidgetItem(match.group(0)))
            self.results_table.setItem(i, 2, QTableWidgetItem(f"{match.start()}-{match.end()}"))
            
            groups = []
            if match.groups():
                for j in range(1, len(match.groups()) + 1):
                    if match.start(j) != -1 and match.end(j) != -1:
                        groups.append(f"{j}: '{match.group(j)}'")
            
            self.results_table.setItem(i, 3, QTableWidgetItem("; ".join(groups) if groups else "-"))
        
        self._show_status(f"{len(matches)} coincidencias encontradas")

    def _update_statistics(self, matches, text):
        total_len = len(text)
        match_lengths = [match.end() - match.start() for match in matches]
        matched_len = sum(match_lengths)
        
        if total_len > 0:
            coverage = (matched_len / total_len) * 100
            avg_len = matched_len / len(matches)
            min_len = min(match_lengths)
            max_len = max(match_lengths)
            self.stats_label.setText(
                f"Longitud: avg={avg_len:.1f} min={min_len} max={max_len} | "
                f"Cubierto: {coverage:.1f}%"
            )
        else:
            self.stats_label.setText("Longitud: - | Cubierto: -")

    def _highlight_matches(self, text, matches):
        self._clear_highlights()
        
        max_groups = max(len(match.groups()) for match in matches) if matches else 0
        colors = self._generate_colors(max_groups)
        
        for match in matches:
            self._highlight_range(match.start(), match.end(), colors[0])
            
            for j in range(1, len(match.groups()) + 1):
                try:
                    start, end = match.span(j)
                    if start != -1 and end != -1:
                        color_idx = j % len(colors)
                        self._highlight_range(start, end, colors[color_idx])
                except IndexError:
                    continue

    def _generate_colors(self, max_groups):
        if max_groups <= len(self.BASE_COLORS):
            return self.BASE_COLORS
        
        colors = list(self.BASE_COLORS)
        for i in range(len(colors), max_groups + 1):
            hue = (i * 360 // (max_groups + 1)) % 360
            colors.append(QColor.fromHsl(hue, 150, 200))
        return colors

    def _highlight_range(self, start, end, color):
        cursor = self.test_text.textCursor()
        fmt = QTextCharFormat()
        fmt.setBackground(color)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        cursor.mergeCharFormat(fmt)

    def _clear_highlights(self):
        cursor = self.test_text.textCursor()
        cursor.select(QTextCursor.Document)
        fmt = QTextCharFormat()
        fmt.setBackground(Qt.transparent)
        cursor.mergeCharFormat(fmt)
        cursor.clearSelection()

    def _filter_snippets(self):
        category = self.category_combo.currentText()
        self.snippets_list.clear()
        
        for snippet in self.snippets:
            if category == "Todos" or snippet["category"] == category:
                self.snippets_list.addItem(f"{snippet['name']}: {snippet['pattern']}")
    
    def _on_regex_text_changed(self):
        if self.auto_exec_check.isChecked():
            self.regex_timer.start()

    def _on_test_text_changed(self):
        if self.auto_exec_check.isChecked():
            self.text_timer.start()

    def _get_help_html(self):
        return """
        <style>
            body { 
                font-family: 'Segoe UI', Arial, sans-serif; 
                background-color: #ffffff; 
                color: #495057; 
                padding: 15px;
            }
            h1 { 
                color: #495057; 
                border-bottom: 2px solid #D48F3F; 
                padding-bottom: 10px; 
                margin-top: 0;
            }
            h2 { 
                color: #D48F3F; 
                margin-top: 20px;
            }
            table {
                border-collapse: collapse; 
                width: 100%; 
                margin: 15px 0;
                background-color: #ffffff;
                border-radius: 6px;
                overflow: hidden;
                box-shadow: 0 1px 3px rgba(0,0,0,0.1);
            }
            th {
                background-color: #f8f9fa; 
                color: #495057;
                text-align: left; 
                padding: 12px;
                font-weight: 600;
            }
            td {
                padding: 10px; 
                border-bottom: 1px solid #dee2e6;
            }
            tr:nth-child(even) {
                background-color: #f8f9fa;
            }
            tr:hover {
                background-color: #e9ecef;
            }
            code {
                background-color: #f8f9fa; 
                padding: 2px 6px; 
                border-radius: 4px;
                font-family: Consolas, monospace;
                color: #e74c3c;
            }
            .example {
                background-color: #f8f9fa; 
                padding: 15px; 
                border-left: 4px solid #D48F3F;
                border-radius: 0 6px 6px 0;
                margin: 15px 0;
                box-shadow: 0 1px 3px rgba(0,0,0,0.05);
            }
            .example-title {
                font-weight: 600;
                color: #495057;
                margin-bottom: 8px;
            }
            .note {
                background-color: #e8f5e9;
                padding: 10px;
                border-radius: 4px;
                margin: 15px 0;
                border-left: 4px solid #4CAF50;
            }
        </style>
        <h1>Ayuda de Expresiones Regulares</h1>
        <p>Guía completa para comprender y utilizar expresiones regulares de manera efectiva</p>
        
        <h2>Conceptos Básicos</h2>
        <p>Las expresiones regulares (regex) son patrones que describen conjuntos de cadenas de caracteres. Son extremadamente útiles para:</p>
        <ul>
            <li>Validación de datos (emails, números de teléfono, etc.)</li>
            <li>Búsqueda y reemplazo de texto</li>
            <li>Extracción de información específica</li>
            <li>División de cadenas</li>
        </ul>
        
        <h2>Meta Caracteres</h2>
        <table>
            <tr><th>Carácter</th><th>Descripción</th><th>Ejemplo</th></tr>
            <tr><td><code>.</code></td><td>Cualquier carácter (excepto nueva línea)</td><td><code>a.c</code> → "abc", "a c"</td></tr>
            <tr><td><code>^</code></td><td>Inicio de cadena</td><td><code>^a</code> → "a" al inicio</td></tr>
            <tr><td><code>$</code></td><td>Fin de cadena</td><td><code>a$</code> → "a" al final</td></tr>
            <tr><td><code>*</code></td><td>0 o más repeticiones</td><td><code>a*b</code> → "b", "ab", "aab"</td></tr>
            <tr><td><code>+</code></td><td>1 o más repeticiones</td><td><code>a+b</code> → "ab", "aab"</td></tr>
            <tr><td><code>?</code></td><td>0 o 1 repetición</td><td><code>a?b</code> → "b", "ab"</td></tr>
            <tr><td><code>{n}</code></td><td>Exactamente n repeticiones</td><td><code>a{3}</code> → "aaa"</td></tr>
            <tr><td><code>{n,}</code></td><td>n o más repeticiones</td><td><code>a{2,}</code> → "aa", "aaa"</td></tr>
            <tr><td><code>{n,m}</code></td><td>Entre n y m repeticiones</td><td><code>a{2,4}</code> → "aa", "aaa"</td></tr>
            <tr><td><code>|</code></td><td>Operador OR (alternativa)</td><td><code>a|b</code> → "a" o "b"</td></tr>
            <tr><td><code>()</code></td><td>Grupo de captura</td><td><code>(ab)+</code> → "ab", "abab"</td></tr>
            <tr><td><code>[]</code></td><td>Conjunto de caracteres</td><td><code>[aeiou]</code> → Cualquier vocal</td></tr>
            <tr><td><code>[^]</code></td><td>Caracteres excluidos</td><td><code>[^0-9]</code> → Cualquier carácter no numérico</td></tr>
            <tr><td><code>\\</code></td><td>Escapar caracteres especiales</td><td><code>\\.</code> → Coincide con un punto</td></tr>
        </table>
        
        <h2>Clases Predefinidas</h2>
        <table>
            <tr><th>Clase</th><th>Equivalente</th><th>Descripción</th></tr>
            <tr><td><code>\\d</code></td><td><code>[0-9]</code></td><td>Dígito numérico</td></tr>
            <tr><td><code>\\D</code></td><td><code>[^0-9]</code></td><td>No dígito</td></tr>
            <tr><td><code>\\w</code></td><td><code>[a-zA-Z0-9_]</code></td><td>Carácter de palabra</td></tr>
            <tr><td><code>\\W</code></td><td><code>[^\\w]</code></td><td>No carácter de palabra</td></tr>
            <tr><td><code>\\s</code></td><td><code>[ \\t\\n\\r\\f\\v]</code></td><td>Espacio en blanco</td></tr>
            <tr><td><code>\\S</code></td><td><code>[^\\s]</code></td><td>No espacio en blanco</td></tr>
            <tr><td><code>\\b</code></td><td></td><td>Límite de palabra</td></tr>
            <tr><td><code>\\B</code></td><td></td><td>No límite de palabra</td></tr>
        </table>
        
        <div class="note">
            <strong>Nota:</strong> Las clases predefinidas como <code>\\d</code> y <code>\\w</code> son más eficientes que sus equivalentes manuales.
        </div>
        
        <h2>Modificadores (Flags)</h2>
        <ul>
            <li><strong>i (IGNORECASE)</strong>: Ignora diferencias entre mayúsculas y minúsculas</li>
            <li><strong>m (MULTILINE)</strong>: Permite que ^ y $ coincidan al inicio y final de cada línea</li>
            <li><strong>s (DOTALL)</strong>: Hace que . coincida con cualquier carácter, incluyendo nueva línea</li>
            <li><strong>x (VERBOSE)</strong>: Permite comentarios y espacios para hacer regex más legible</li>
        </ul>
        
        <h2>Ejemplos Comunes</h2>
        <div class="example">
            <div class="example-title">Validación de email</div>
            <code>[\\w\\.-]+@[\\w\\.-]+\\.[a-zA-Z]{2,}</code>
            <p>Ejemplos válidos: usuario@dominio.com, nombre.apellido@sub.dominio.org</p>
        </div>
        
        <div class="example">
            <div class="example-title">Extracción de URLs</div>
            <code>https?://[^\\s]+</code>
            <p>Coincide con: http://ejemplo.com, https://sub.dominio.org/ruta</p>
        </div>
        
        <div class="example">
            <div class="example-title">Formato de fecha (YYYY-MM-DD)</div>
            <code>\\d{4}-\\d{2}-\\d{2}</code>
            <p>Coincide con: 2023-08-15, 1999-12-31</p>
        </div>
        
        <div class="example">
            <div class="example-title">Números de teléfono</div>
            <code>(\\+\\d{1,3}\\s?)?(\\d{3,4}[-\\s]?){2}\\d{3,4}</code>
            <p>Coincide con: +34 912 345 678, 555-1234, 1234567890</p>
        </div>
        
        <h2>Consejos de Rendimiento</h2>
        <ul>
            <li>Evita backtracking excesivo con cuantificadores anidados</li>
            <li>Utiliza clases de caracteres específicas en lugar de <code>.*?</code></li>
            <li>Prefiere cuantificadores posesivos (<code>*+</code>, <code>++</code>) cuando sea posible</li>
            <li>Ancla tus expresiones con <code>^</code> y <code>$</code> cuando sea apropiado</li>
        </ul>
        """

    def _show_status(self, message, error=False):
        self.status_label.setText(message)
        if error:
            self.status_label.setStyleSheet("color: #e74c3c; font-weight: bold;")
        else:
            self.status_label.setStyleSheet("color: #27ae60; font-weight: bold;")

    def _update_history(self, pattern):
        if pattern and pattern not in self.history:
            self.history.append(pattern)
            self.history_combo.addItem(pattern)
            self._save_history()

    def _filter_history(self, text):
        if not text:
            self.history_completer.setModel(self.history_combo.model())
            return
        
        filtered = [item for item in self.history if text in item]
        self.history_completer.setModel(QStringListModel(filtered))

    def _load_from_history(self, text):
        if text:
            self.regex_input.setPlainText(text)

    def _clear_history(self):
        self.history = []
        self.history_combo.clear()
        self._save_history()
        self._show_status("Historial limpiado")

    def _save_history(self):
        settings = QSettings("RegexEditor")
        settings.setValue("history", self.history)

    def _load_history(self):
        settings = QSettings("RegexEditor")
        self.history = settings.value("history", [])
        self.history_combo.addItems(self.history)

    def _save_project(self):
        regex_pattern = self.regex_input.toPlainText().strip()
        if regex_pattern and not self._validate_pattern(regex_pattern):
            return
        
        project = {
            "regex": regex_pattern,
            "test_text": self.test_text.toPlainText(),
            "flags": {
                "ignore_case": self.flag_ignore_case.isChecked(),
                "multiline": self.flag_multiline.isChecked(),
                "dotall": self.flag_dotall.isChecked(),
                "verbose": self.flag_verbose.isChecked()
            },
            "snippets": self.snippets
        }
        
        file_name, _ = QFileDialog.getSaveFileName(
            self, "Guardar Proyecto", "", "JSON (*.json);;Todos los archivos (*)"
        )
        
        if file_name:
            try:
                with open(file_name, 'w') as f:
                    json.dump(project, f, indent=2)
                self._show_status(f"Proyecto guardado en {file_name}")
            except Exception as e:
                self._show_status(f"Error al guardar: {str(e)}", True)

    def _load_project(self):
        file_name, _ = QFileDialog.getOpenFileName(
            self, "Cargar Proyecto", "", "JSON (*.json);;Todos los archivos (*)"
        )
        
        if not file_name:
            return
        
        try:
            with open(file_name, 'r') as f:
                project = json.load(f)
            
            self.regex_input.setPlainText(project.get("regex", ""))
            self.test_text.setPlainText(project.get("test_text", ""))
            
            flags = project.get("flags", {})
            self.flag_ignore_case.setChecked(flags.get("ignore_case", False))
            self.flag_multiline.setChecked(flags.get("multiline", False))
            self.flag_dotall.setChecked(flags.get("dotall", False))
            self.flag_verbose.setChecked(flags.get("verbose", False))
            
            self.snippets = project.get("snippets", self.snippets)
            self._filter_snippets()
            
            self._update_history(project.get("regex", ""))
            
            self._show_status(f"Proyecto cargado desde {file_name}")
        except Exception as e:
            self._show_status(f"Error al cargar: {str(e)}", True)

    def _insert_example(self):
        self.regex_input.setPlainText(r"(\b\w+\b)\s+(\d+)")
        self.test_text.setPlainText(
            "Esta es una prueba con 123 números y palabras\n"
            "Otra línea con 4567 valores diferentes\n"
            "Tercera línea 890 con más datos"
        )
        self.flag_multiline.setChecked(True)
        self._show_status("Ejemplo insertado")

    def _generate_examples(self):
        regex_pattern = self.regex_input.toPlainText().strip()
        if not regex_pattern:
            self._show_status("No hay expresión regular", True)
            return
            
        try:
            examples = [exrex.getone(regex_pattern) for _ in range(5)]
            self.test_text.setPlainText("\n".join(examples))
            self._show_status("5 ejemplos generados")
        except Exception as e:
            self._show_status(f"Error al generar: {str(e)}", True)

    def _insert_snippet(self, item):
        snippet_text = item.text().split(": ", 1)[1]
        self.regex_input.insertPlainText(snippet_text)
        self._show_status(f"Snippet insertado: {snippet_text}")

    def _validate_pattern(self, pattern):
        try:
            re.compile(pattern)
            return True
        except re.error as e:
            self._show_status(f"Error en patrón: {str(e)}", True)
            return False

    def _add_custom_snippet(self):
        name = self.custom_snippet_name.text().strip()
        pattern = self.custom_snippet_input.text().strip()
        
        if not name or not pattern:
            self._show_status("Nombre y patrón requeridos", True)
            return
        
        if not self._validate_pattern(pattern):
            return
        
        new_snippet = {"name": name, "pattern": pattern, "category": "Personalizados"}
        self.snippets.append(new_snippet)
        self._filter_snippets()
        self.custom_snippet_name.clear()
        self.custom_snippet_input.clear()
        self._show_status("Snippet personalizado añadido")

    def _navigate_to_match(self, row, column):
        position_item = self.results_table.item(row, 2)
        if position_item:
            try:
                start, end = map(int, position_item.text().split('-'))
                cursor = self.test_text.textCursor()
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.KeepAnchor)
                self.test_text.setTextCursor(cursor)
                self.test_text.setFocus()
                self.test_text.ensureCursorVisible()
            except:
                pass

    def _show_group_details(self):
        selected = self.results_table.selectedItems()
        if not selected:
            self.group_detail.clear()
            return
            
        row = selected[0].row()
        groups_text = self.results_table.item(row, 3).text()
        self.group_detail.setPlainText(groups_text if groups_text != "-" else "No hay grupos")

    def _load_test_text(self):
        file_name, _ = QFileDialog.getOpenFileName(
            self, "Abrir Texto de Prueba", "", "Archivos de Texto (*.txt);;Todos los archivos (*)"
        )
        if file_name:
            try:
                with open(file_name, 'r', encoding='utf-8') as f:
                    self.test_text.setPlainText(f.read())
                self._show_status(f"Texto cargado desde {file_name}")
            except Exception as e:
                self._show_status(f"Error al cargar: {str(e)}", True)

    def _save_test_text(self):
        text = self.test_text.toPlainText()
        if not text:
            self._show_status("No hay texto para guardar", True)
            return
        
        file_name, _ = QFileDialog.getSaveFileName(
            self, "Guardar Texto de Prueba", "", "Archivos de Texto (*.txt);;Todos los archivos (*)"
        )
        if file_name:
            try:
                with open(file_name, 'w', encoding='utf-8') as f:
                    f.write(text)
                self._show_status(f"Texto guardado en {file_name}")
            except Exception as e:
                self._show_status(f"Error al guardar: {str(e)}", True)

    def _compare_patterns(self):
        pattern1 = self.pattern1_input.toPlainText().strip()
        pattern2 = self.pattern2_input.toPlainText().strip()
        text = self.test_text.toPlainText()
        
        if not pattern1 or not pattern2:
            self._show_status("Ambos patrones requeridos", True)
            return
        
        flags = self._get_flags()
        
        try:
            regex1 = re.compile(pattern1, flags)
            regex2 = re.compile(pattern2, flags)
            
            matches1 = list(regex1.finditer(text))
            matches2 = list(regex2.finditer(text))
            
            self.comparison_table.setRowCount(0)
            
            all_positions = set()
            for match in matches1:
                all_positions.add((match.start(), match.end()))
            for match in matches2:
                all_positions.add((match.start(), match.end()))
            
            sorted_positions = sorted(all_positions, key=lambda x: x[0])
            
            self.comparison_table.setRowCount(len(sorted_positions))
            for i, (start, end) in enumerate(sorted_positions):
                self.comparison_table.setItem(i, 0, QTableWidgetItem(str(i+1)))
                self.comparison_table.setItem(i, 1, QTableWidgetItem(text[start:end]))
                self.comparison_table.setItem(i, 2, QTableWidgetItem(f"{start}-{end}"))
                
                found1 = any(m.start() == start and m.end() == end for m in matches1)
                self.comparison_table.setItem(i, 3, QTableWidgetItem("✓" if found1 else "✗"))
                
                found2 = any(m.start() == start and m.end() == end for m in matches2)
                self.comparison_table.setItem(i, 4, QTableWidgetItem("✓" if found2 else "✗"))
            
            self._show_status(f"Comparación completada: {len(matches1)} vs {len(matches2)} coincidencias")
            
        except re.error as e:
            self._show_status(f"Error en regex: {str(e)}", True)

    def _open_in_regex101(self):
        regex = self.regex_input.toPlainText().strip()
        if not regex:
            self._show_status("No hay expresión regular", True)
            return
        
        flags = ""
        if self.flag_ignore_case.isChecked(): flags += "i"
        if self.flag_multiline.isChecked(): flags += "m"
        if self.flag_dotall.isChecked(): flags += "s"
        if self.flag_verbose.isChecked(): flags += "x"
        
        url = f"https://regex101.com/?regex={quote(regex)}&flags={flags}&testString={quote(self.test_text.toPlainText())}"
        webbrowser.open(url)
        self._show_status("Abriendo en regex101.com...")

    def _run_batch_csv(self):
        file_name, _ = QFileDialog.getOpenFileName(
            self, "Abrir CSV", "", "CSV (*.csv);;Todos los archivos (*)"
        )
        if not file_name:
            return
            
        try:
            with open(file_name, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                if not rows:
                    self._show_status("CSV vacío", True)
                    return
                    
                col, ok = QInputDialog.getItem(
                    self, "Seleccionar columna", "Columna a analizar:", 
                    reader.fieldnames, 0, False
                )
                if not ok or not col:
                    return
                    
                regex_pattern = self.regex_input.toPlainText().strip()
                if not regex_pattern:
                    self._show_status("No hay expresión regular", True)
                    return
                    
                flags = self._get_flags()
                regex = re.compile(regex_pattern, flags)
                
                dialog = QDialog(self)
                dialog.setWindowTitle(f"Resultados: {file_name}")
                dialog.resize(800, 600)
                layout = QVBoxLayout(dialog)
                
                table = QTableWidget()
                table.setColumnCount(4)
                table.setHorizontalHeaderLabels(["#", "Texto", "Coincide", "Grupos"])
                table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
                table.verticalHeader().setVisible(False)
                layout.addWidget(table)
                
                table.setRowCount(len(rows))
                for i, row in enumerate(rows):
                    text = row[col]
                    table.setItem(i, 0, QTableWidgetItem(str(i+1)))
                    table.setItem(i, 1, QTableWidgetItem(text))
                    
                    match = regex.search(text)
                    if match:
                        table.setItem(i, 2, QTableWidgetItem("Sí"))
                        groups = [f"Grupo {j}: {match.group(j)}" for j in range(1, len(match.groups())+1)]
                        table.setItem(i, 3, QTableWidgetItem("\n".join(groups)))
                    else:
                        table.setItem(i, 2, QTableWidgetItem("No"))
                        table.setItem(i, 3, QTableWidgetItem(""))
                
                dialog.exec_()
                self._show_status(f"Procesadas {len(rows)} filas")
                
        except Exception as e:
            self._show_status(f"Error en CSV: {str(e)}", True)

    def _highlight_gaps(self):
        text = self.test_text.toPlainText()
        regex_pattern = self.regex_input.toPlainText().strip()
        
        if not regex_pattern:
            self._show_status("No hay expresión regular", True)
            return
            
        flags = self._get_flags()
        
        try:
            regex = re.compile(regex_pattern, flags)
            matches = list(regex.finditer(text))
            matches.sort(key=lambda m: m.start())
            
            cursor = self.test_text.textCursor()
            fmt = QTextCharFormat()
            fmt.setBackground(QColor("#f8d7da"))
            
            last_end = 0
            for match in matches:
                start = match.start()
                if start > last_end:
                    cursor.setPosition(last_end)
                    cursor.setPosition(start, QTextCursor.KeepAnchor)
                    cursor.mergeCharFormat(fmt)
                last_end = max(last_end, match.end())
            
            if last_end < len(text):
                cursor.setPosition(last_end)
                cursor.setPosition(len(text), QTextCursor.KeepAnchor)
                cursor.mergeCharFormat(fmt)
            
            self._show_status("Zonas sin match resaltadas")
            
        except re.error as e:
            self._show_status(f"Error en regex: {str(e)}", True)

    def _clear_all(self):
        self.regex_input.clear()
        self.test_text.clear()
        self.results_table.setRowCount(0)
        self._clear_highlights()
        self.perf_time_label.setText("0 ms")
        self.warning_label.setText("")
        self.stats_label.setText("Longitud: - | Cubierto: -")
        self.group_detail.clear()
        self._show_status("Todos los campos limpiados")
        
        self.flag_ignore_case.setChecked(False)
        self.flag_multiline.setChecked(False)
        self.flag_dotall.setChecked(False)
        self.flag_verbose.setChecked(False)

    def _handle_regex_error(self, error):
        self._show_status(f"Error en regex: {str(error)}", True)
        self.results_table.setRowCount(1)
        self.results_table.setItem(0, 0, QTableWidgetItem("Error"))
        self.results_table.setItem(0, 1, QTableWidgetItem(str(error)))
        self.results_table.setItem(0, 2, QTableWidgetItem(""))
        self.results_table.setItem(0, 3, QTableWidgetItem(""))
        self._clear_highlights()
        self.perf_time_label.setText("0 ms")
        self.warning_label.setText("")
        self.stats_label.setText("Longitud: - | Cubierto: -")

    def _export_regex(self):
        regex = self.regex_input.toPlainText().strip()
        if not regex:
            self._show_status("No hay regex para exportar", True)
            return
        
        file_name, _ = QFileDialog.getSaveFileName(
            self, "Exportar Regex", "", "Texto (*.txt);;Todos los archivos (*)"
        )
        
        if file_name:
            try:
                with open(file_name, 'w') as f:
                    f.write(regex)
                self._show_status(f"Regex exportado a {file_name}")
            except Exception as e:
                self._show_status(f"Error al exportar: {str(e)}", True)

    def _export_results(self):
        if self.results_table.rowCount() == 0:
            self._show_status("No hay resultados para exportar", True)
            return
        
        file_name, _ = QFileDialog.getSaveFileName(
            self, "Exportar Resultados", "", "CSV (*.csv);;Todos los archivos (*)"
        )
        
        if not file_name:
            return
        
        try:
            with open(file_name, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(["Número", "Coincidencia", "Posición", "Grupos"])
                for i in range(self.results_table.rowCount()):
                    row = [self.results_table.item(i, j).text() for j in range(4)]
                    writer.writerow(row)
            self._show_status(f"Resultados exportados a {file_name}")
        except Exception as e:
            self._show_status(f"Error al exportar: {str(e)}", True)

    def _export_html(self):
        if self.results_table.rowCount() == 0:
            self._show_status("No hay resultados para exportar", True)
            return
        
        file_name, _ = QFileDialog.getSaveFileName(
            self, "Exportar HTML", "", "HTML (*.html);;Todos los archivos (*)"
        )
        
        if not file_name:
            return
        
        try:
            regex = self.regex_input.toPlainText().strip()
            text = self.test_text.toPlainText()
            
            html = f"""<!DOCTYPE html>
            <html>
            <head><meta charset="UTF-8"><title>Resultados de Regex</title>
            <style>body{{font-family:Arial}} table{{border-collapse:collapse;width:100%}} th,td{{border:1px solid #ddd;padding:8px}} th{{background-color:#f2f2f2}}</style>
            </head>
            <body>
                <h1>Resultados de Expresión Regular</h1>
                <p><strong>Expresión:</strong> <code>{regex}</code></p>
                <p><strong>Texto:</strong></p>
                <pre>{text}</pre>
                <h2>Coincidencias</h2>
                <table>
                    <tr><th>#</th><th>Coincidencia</th><th>Posición</th><th>Grupos</th></tr>"""
            
            for i in range(self.results_table.rowCount()):
                num = self.results_table.item(i, 0).text()
                match = self.results_table.item(i, 1).text()
                pos = self.results_table.item(i, 2).text()
                groups = self.results_table.item(i, 3).text()
                html += f"<tr><td>{num}</td><td>{match}</td><td>{pos}</td><td>{groups}</td></tr>"
            
            html += "</table></body></html>"
            
            with open(file_name, 'w', encoding='utf-8') as f:
                f.write(html)
            
            self._show_status(f"HTML exportado a {file_name}")
        except Exception as e:
            self._show_status(f"Error al exportar: {str(e)}", True)


if __name__ == "__main__":
    app = QApplication([])
    app.setPalette(QPalette(QColor("#ffffff")))
    
    if getattr(sys, 'frozen', False):
        basedir = sys._MEIPASS
    else:
        basedir = os.path.dirname(os.path.abspath(__file__))
    icon_path = os.path.join(basedir, 'icon.ico')
    
    window = RegexEditor(icon_path)
    window.show()
    app.exec_()