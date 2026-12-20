"""Editable physical model table; keep the original manifest and comments."""
import copy
from pathlib import Path
from PyQt5 import QtWidgets as W
from launcher.core import read_document, dump_document, atomic_write
from launcher.presentation import label
from launcher.help_view import show_parameter_help
from launcher.terminal_state import validate_model


class ModelEditor(W.QDialog):
    def __init__(self,path,parent=None):
        super().__init__(parent)
        self.path=Path(path);self.original=self.path.read_text();self.model=read_document(path)
        self.setWindowTitle('Shared velocity model');self.resize(820,min(900,W.QApplication.primaryScreen().availableGeometry().height()-60))
        outer=W.QVBoxLayout(self)
        scroll=W.QScrollArea();scroll.setWidgetResizable(True);body=W.QWidget();layout=W.QVBoxLayout(body)
        layout.setSizeConstraint(W.QLayout.SetMinimumSize);scroll.setWidget(body);outer.addWidget(scroll,1)
        name=W.QLabel(str(self.path));name.setWordWrap(True);layout.addWidget(name)
        layout.addWidget(W.QLabel('Mean sea level | positive down | depth: km | velocity: km/s'))
        def with_help(widget,path):
            row=W.QWidget();line=W.QHBoxLayout(row);line.setContentsMargins(0,0,0,0)
            line.addWidget(widget,1);button=W.QPushButton('?');button.setFixedWidth(32);button.setStyleSheet('padding:0px;')
            button.clicked.connect(lambda:show_parameter_help(self,path));line.addWidget(button)
            return row
        form=W.QFormLayout();self.identity=W.QLineEdit(str(self.model['model']['id']));form.addRow('Model ID',with_help(self.identity,'model.id'))
        self.kind=W.QComboBox();self.kind.addItems(['1d','0d']);self.kind.setCurrentText(self.model.get('model',{}).get('type','1d'))
        form.addRow('Shared default model',with_help(self.kind,'model.type'))
        form.addRow(W.QLabel('0D: homogeneous velocity model'))
        h=self.model.get('homogeneous',{'vp_km_s':6.,'vs_km_s':3.5})
        self.uniform={}
        for key,title in [('vp_km_s','0D Vp (km/s)'),('vs_km_s','0D Vs (km/s)')]:
            edit=W.QLineEdit(str(h[key]));self.uniform[key]=edit
            form.addRow(title,with_help(edit,'model.homogeneous.'+key))
        form.addRow(W.QLabel('1D: depth-dependent velocity model'))
        self.mode=W.QComboBox();self.mode.addItems(['velocity_nodes','affine_p_travel_time'])
        self.mode.setCurrentText(self.model['s_wave']['representation']);form.addRow('S-wave representation',with_help(self.mode,'model.s_wave.representation'))
        self.scale=W.QLineEdit(str(self.model['s_wave'].get('scale','')))
        self.offset=W.QLineEdit(str(self.model['s_wave'].get('offset_s','')))
        form.addRow('S-wave travel-time scale',with_help(self.scale,'model.s_wave.scale'));form.addRow('S-wave travel-time offset (s)',with_help(self.offset,'model.s_wave.offset_s'))
        layout.addLayout(form)
        note=W.QLabel('Vs is used in velocity_nodes mode. Affine mode uses T_S = scale * T_P + offset_s.');note.setWordWrap(True);layout.addWidget(note)
        self.table=W.QTableWidget(0,3);self.table.setHorizontalHeaderLabels(['Depth (km)','Vp (km/s)','Vs (km/s)'])
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.Stretch)
        columns=W.QHBoxLayout()
        for column,key in enumerate(['depth_km','vp_km_s','vs_km_s']):
            path='model.nodes.'+key
            button=W.QPushButton(['Depth ?','Vp ?','Vs ?'][column]);button.clicked.connect(lambda checked=False,p=path:show_parameter_help(self,p));columns.addWidget(button)
        layout.addLayout(columns)
        for node in self.model['p_velocity_nodes']:
            self.add_node([str(node.get(k,'')) for k in ['depth_km','vp_km_s','vs_km_s']])
        layout.addWidget(self.table,1)
        buttons=W.QHBoxLayout();add=W.QPushButton('Add node');add.clicked.connect(lambda:self.add_node(['','','']))
        delete=W.QPushButton('Delete selected node');delete.clicked.connect(self.delete_node)
        buttons.addWidget(add);buttons.addWidget(delete);buttons.addStretch();layout.addLayout(buttons)
        grid=W.QFormLayout();self.grid={}
        for key,value in self.model['grid'].items():
            edit=W.QLineEdit(str(value));self.grid[key]=edit;grid.addRow(label(key),with_help(edit,'model.grid.'+key))
        layout.addLayout(grid)
        warning=W.QLabel('Table coverage differs from the event search range and PyOcto cell sizes. Saving the model invalidates its old travel-time cache.');warning.setWordWrap(True);layout.addWidget(warning)
        action=W.QDialogButtonBox(W.QDialogButtonBox.Save|W.QDialogButtonBox.Cancel)
        action.accepted.connect(self.save);action.rejected.connect(self.reject);outer.addWidget(action)
        self.mode.currentTextChanged.connect(self.mode_changed);self.mode_changed()

    def mode_changed(self,*args):
        affine=self.mode.currentText()=='affine_p_travel_time'
        self.scale.setEnabled(affine);self.offset.setEnabled(affine)
        self.table.horizontalHeaderItem(2).setText('Vs (km/s) - inactive' if affine else 'Vs (km/s)')

    def add_node(self,values):
        row=self.table.rowCount();self.table.insertRow(row)
        for column,value in enumerate(values):self.table.setItem(row,column,W.QTableWidgetItem(value))
        self.table.setCurrentCell(row,0)

    def delete_node(self):
        row=self.table.currentRow()
        if row>=0:self.table.removeRow(row)

    def candidate(self):
        model=copy.deepcopy(self.model);model['model']['id']=self.identity.text()
        model['model']['type']=self.kind.currentText()
        model['homogeneous']={key:float(edit.text()) for key,edit in self.uniform.items()}
        model['s_wave']['representation']=self.mode.currentText()
        if self.mode.currentText()=='affine_p_travel_time':
            model['s_wave']['scale']=float(self.scale.text());model['s_wave']['offset_s']=float(self.offset.text())
        nodes=[]
        for row in range(self.table.rowCount()):
            node={}
            for column,key in enumerate(['depth_km','vp_km_s','vs_km_s']):
                item=self.table.item(row,column);text=item.text().strip() if item else ''
                if key=='vs_km_s' and not text:continue
                node[key]=float(text)
            nodes.append(node)
        model['p_velocity_nodes']=nodes
        for key,edit in self.grid.items():model['grid'][key]=float(edit.text())
        validate_model(model);return model

    def save(self):
        try:
            candidate=self.candidate()
            if self.path.read_text()!=self.original:raise ValueError('Model changed outside this editor. Reopen it before saving.')
            if candidate!=self.model:atomic_write(self.path,dump_document(candidate))
        except (ValueError,OSError,KeyError,TypeError) as exc:
            W.QMessageBox.warning(self,'Cannot save model',str(exc));return
        self.accept()
