"""Audit source language and numerical-code preservation after layout changes."""
import ast
import hashlib
import io
from pathlib import Path
import re
import tokenize

CJK = re.compile(r'[\u3400-\u9fff]')


def canonical_ast(source):
    """Ignore documentation and documented installation-path relocations only."""
    class Normalize(ast.NodeTransformer):
        def visit_Constant(self, node):
            if isinstance(node.value, str):
                value = re.sub(r'(?<![\w/])(1_download|2_pick|3_associate|4_absolute|5_relocate|6_magnitude|7_bootstrap)(?=$|/)', r'engines/\1', node.value)
                value = value.replace('震级.py', 'local_magnitude.py').replace('必要文件.py', 'prepare_inputs.py')
                for name in ('mendocino_nby.pkl','mendocino_nby.crt','template_1d.model.yaml','FORMAT.md'):
                    value = value.replace('engines/3_associate/velocity_models/'+name,'resources/models/'+name)
                value = value.replace('engines/6_magnitude/stations_response_mendocino.xml','resources/responses/mendocino.xml')
                node.value = value
            return node

        def visit_Subscript(self, node):
            node = self.generic_visit(node)
            if (isinstance(node.value, ast.Attribute) and node.value.attr == 'parents'
                    and '__file__' in ast.unparse(node.value)
                    and isinstance(node.slice, ast.Constant) and node.slice.value in (1,2)):
                node.slice = ast.Constant(value='INSTALLATION_ROOT')
            return node

        def strip_doc(self, node):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                node.body = node.body[1:]
            return self.generic_visit(node)

        visit_Module = strip_doc
        visit_FunctionDef = strip_doc
        visit_AsyncFunctionDef = strip_doc
        visit_ClassDef = strip_doc
    return ast.dump(Normalize().visit(ast.parse(source)), include_attributes=False)


def ast_digest(source):
    return hashlib.sha256(canonical_ast(source).encode()).hexdigest()


def language_findings(root, directories):
    findings=[]
    for directory in directories:
        for path in (Path(root)/directory).rglob('*'):
            if '__pycache__' in path.parts or not path.is_file():
                continue
            if CJK.search(path.name):
                findings.append({'path':str(path),'kind':'filename'})
            if path.suffix!='.py':
                continue
            source=path.read_text()
            for token in tokenize.generate_tokens(io.StringIO(source).readline):
                if token.type==tokenize.COMMENT and CJK.search(token.string):
                    findings.append({'path':str(path),'line':token.start[0],'kind':'comment'})
            for node in ast.walk(ast.parse(source)):
                if isinstance(node,(ast.Module,ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                    doc=ast.get_docstring(node)
                    if doc and CJK.search(doc):
                        findings.append({'path':str(path),'line':getattr(node,'lineno',1),'kind':'docstring'})
    return findings
