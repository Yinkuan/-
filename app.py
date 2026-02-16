#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文件整理系统 - Flask后端
功能：创建教学档案文件夹结构、上传文件、检查文件结构、预览/重命名/删除/转换文件
"""

import os
import json
import shutil
import subprocess
import mimetypes
import base64
from pathlib import Path
from flask import (
    Flask, render_template, request, jsonify, send_file,
    send_from_directory
)
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB max upload
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')

# 确保上传目录存在
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ============================================================
# 课程属性对应的子文件夹定义
# ============================================================
EXAM_COURSE_FOLDERS = [
    "课表",
    "课程标准",
    "授课计划（word+pdf版本）",
    "课程教案",
    "课程PPT",
    "课程教材封面封底目录",
    "空白试卷+评分标准",
    "考勤表",
    "平时成绩记录表",
    "成绩单",
    "课程试卷分析表",
    "作业",
]

CHECK_TRAIN_COURSE_FOLDERS = [
    "课表",
    "课程标准",
    "授课计划（word+pdf版本）",
    "课程教案",
    "课程PPT",
    "课程教材封面封底目录",
    "考勤表",
    "平时成绩记录表",
    "成绩单",
    "课程试卷分析表",
    "课程考核方式说明及佐证",
    "作业",
]

INTERN_COURSE_FOLDERS = [
    "课表",
    "课程标准",
    "实施方案（含授课计划）",
    "考勤表",
    "成绩单",
    "课程试卷分析表",
    "课程教案",
]

COURSE_TYPE_MAP = {
    "考试课": EXAM_COURSE_FOLDERS,
    "考查课": CHECK_TRAIN_COURSE_FOLDERS,
    "实训课": CHECK_TRAIN_COURSE_FOLDERS,
    "实习课": INTERN_COURSE_FOLDERS,
}


def get_numbered_folders(course_type):
    """获取带序号的子文件夹列表"""
    folders = COURSE_TYPE_MAP.get(course_type, [])
    return [f"{i+1}. {name}" for i, name in enumerate(folders)]


def build_full_path(base_path, serial, name, year_start, year_end, semester,
                    course_name, course_type):
    """构建完整的文件夹路径结构"""
    level1 = f"ZR-{serial}-{name}"
    level2 = f"{year_start}-{year_end}-{semester}学期"
    level3 = f"《{course_name}》（{course_type}）"
    level4 = f"ZR-{serial}-{name}"

    root = os.path.join(base_path, level1, level2, level3, level4)
    numbered = get_numbered_folders(course_type)
    return root, numbered, [level1, level2, level3, level4]


# ============================================================
# 路由
# ============================================================

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/create_structure', methods=['POST'])
def create_structure():
    """创建文件夹结构"""
    data = request.json
    base_path = data.get('base_path', '').strip()
    serial = data.get('serial', '').strip()
    name = data.get('name', '').strip()
    year_start = data.get('year_start', '').strip()
    year_end = data.get('year_end', '').strip()
    semester = data.get('semester', '').strip()
    course_name = data.get('course_name', '').strip()
    course_type = data.get('course_type', '').strip()
    custom_folders = data.get('custom_folders', None)  # 前端传入自定义列表

    if not all([base_path, serial, name, year_start, year_end, semester,
                course_name, course_type]):
        return jsonify({'success': False, 'message': '请填写所有必填项'}), 400

    root, numbered, levels = build_full_path(
        base_path, serial, name, year_start, year_end, semester,
        course_name, course_type
    )

    # 如果前端传了自定义列表，用自定义的替代标准列表
    if custom_folders and isinstance(custom_folders, list):
        numbered = custom_folders

    try:
        for folder in numbered:
            os.makedirs(os.path.join(root, folder), exist_ok=True)

        return jsonify({
            'success': True,
            'message': '文件夹结构创建成功',
            'root_path': root,
            'folders': numbered,
            'levels': levels,
            'full_path': os.path.join(base_path, levels[0]),
        })
    except Exception as e:
        return jsonify({'success': False, 'message': f'创建失败: {str(e)}'}), 500


@app.route('/api/upload_file', methods=['POST'])
def upload_file():
    """上传文件到指定子文件夹"""
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': '没有选择文件'}), 400

    file = request.files['file']
    target_dir = request.form.get('target_dir', '').strip()
    custom_name = request.form.get('custom_name', '').strip()

    if not file.filename:
        return jsonify({'success': False, 'message': '文件名为空'}), 400
    if not target_dir:
        return jsonify({'success': False, 'message': '目标路径为空'}), 400

    os.makedirs(target_dir, exist_ok=True)

    if custom_name:
        ext = os.path.splitext(file.filename)[1]
        filename = custom_name + ext
    else:
        filename = file.filename

    # 避免重名覆盖
    save_path = os.path.join(target_dir, filename)
    if os.path.exists(save_path):
        base, ext = os.path.splitext(filename)
        counter = 1
        while os.path.exists(save_path):
            save_path = os.path.join(target_dir, f"{base}({counter}){ext}")
            counter += 1

    file.save(save_path)
    return jsonify({
        'success': True,
        'message': f'文件 {os.path.basename(save_path)} 上传成功',
        'filename': os.path.basename(save_path),
        'filepath': save_path,
    })


@app.route('/api/scan_structure', methods=['POST'])
def scan_structure():
    """扫描文件夹结构并返回树形数据"""
    data = request.json
    root_path = data.get('root_path', '').strip()

    if not root_path or not os.path.isdir(root_path):
        return jsonify({'success': False, 'message': '路径不存在或无效'}), 400

    def walk_dir(path, depth=0):
        node = {
            'name': os.path.basename(path),
            'path': path,
            'type': 'directory',
            'children': [],
        }
        try:
            entries = sorted(os.listdir(path))
        except PermissionError:
            return node

        for entry in entries:
            full = os.path.join(path, entry)
            if os.path.isdir(full):
                node['children'].append(walk_dir(full, depth + 1))
            else:
                size = os.path.getsize(full)
                node['children'].append({
                    'name': entry,
                    'path': full,
                    'type': 'file',
                    'size': size,
                    'ext': os.path.splitext(entry)[1].lower(),
                })
        return node

    tree = walk_dir(root_path)
    return jsonify({'success': True, 'tree': tree})


@app.route('/api/rename_file', methods=['POST'])
def rename_file():
    """重命名文件或文件夹"""
    data = request.json
    old_path = data.get('old_path', '').strip()
    new_name = data.get('new_name', '').strip()

    if not old_path or not os.path.exists(old_path):
        return jsonify({'success': False, 'message': '原路径不存在'}), 400
    if not new_name:
        return jsonify({'success': False, 'message': '新名称不能为空'}), 400

    parent = os.path.dirname(old_path)
    new_path = os.path.join(parent, new_name)

    if os.path.exists(new_path):
        return jsonify({'success': False, 'message': '同名文件已存在'}), 400

    try:
        os.rename(old_path, new_path)
        return jsonify({'success': True, 'message': '重命名成功', 'new_path': new_path})
    except Exception as e:
        return jsonify({'success': False, 'message': f'重命名失败: {str(e)}'}), 500


@app.route('/api/delete_file', methods=['POST'])
def delete_file():
    """删除文件或文件夹"""
    data = request.json
    path = data.get('path', '').strip()

    if not path or not os.path.exists(path):
        return jsonify({'success': False, 'message': '路径不存在'}), 400

    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
        return jsonify({'success': True, 'message': '删除成功'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'删除失败: {str(e)}'}), 500


@app.route('/api/replace_file', methods=['POST'])
def replace_file():
    """替换文件"""
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': '没有选择文件'}), 400

    file = request.files['file']
    target_path = request.form.get('target_path', '').strip()

    if not target_path:
        return jsonify({'success': False, 'message': '目标路径为空'}), 400

    try:
        if os.path.exists(target_path):
            os.remove(target_path)
        file.save(target_path)
        return jsonify({'success': True, 'message': '文件替换成功'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'替换失败: {str(e)}'}), 500


@app.route('/api/create_folder', methods=['POST'])
def create_folder():
    """创建单个文件夹"""
    data = request.json
    path = data.get('path', '').strip()
    if not path:
        return jsonify({'success': False, 'message': '路径不能为空'}), 400
    try:
        os.makedirs(path, exist_ok=True)
        return jsonify({'success': True, 'message': '文件夹创建成功'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'创建失败: {str(e)}'}), 500


@app.route('/api/word_to_pdf', methods=['POST'])
def word_to_pdf():
    """Word转PDF（使用LibreOffice）"""
    data = request.json
    file_path = data.get('file_path', '').strip()

    if not file_path or not os.path.exists(file_path):
        return jsonify({'success': False, 'message': '文件不存在'}), 400

    ext = os.path.splitext(file_path)[1].lower()
    if ext not in ('.doc', '.docx'):
        return jsonify({'success': False, 'message': '只支持Word文件转换'}), 400

    output_dir = os.path.dirname(file_path)
    try:
        result = subprocess.run(
            ['libreoffice', '--headless', '--convert-to', 'pdf',
             '--outdir', output_dir, file_path],
            capture_output=True, text=True, timeout=60
        )
        if result.returncode == 0:
            pdf_name = os.path.splitext(os.path.basename(file_path))[0] + '.pdf'
            pdf_path = os.path.join(output_dir, pdf_name)
            return jsonify({
                'success': True,
                'message': f'转换成功: {pdf_name}',
                'pdf_path': pdf_path,
            })
        else:
            return jsonify({'success': False,
                            'message': f'转换失败: {result.stderr}'}), 500
    except FileNotFoundError:
        return jsonify({'success': False,
                        'message': 'LibreOffice未安装，无法转换'}), 500
    except subprocess.TimeoutExpired:
        return jsonify({'success': False, 'message': '转换超时'}), 500


@app.route('/api/preview_file', methods=['POST'])
def preview_file():
    """预览文件内容"""
    data = request.json
    file_path = data.get('file_path', '').strip()

    if not file_path or not os.path.exists(file_path):
        return jsonify({'success': False, 'message': '文件不存在'}), 400

    ext = os.path.splitext(file_path)[1].lower()
    size = os.path.getsize(file_path)

    # 图片
    if ext in ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.svg'):
        mime = mimetypes.guess_type(file_path)[0] or 'image/png'
        with open(file_path, 'rb') as f:
            b64 = base64.b64encode(f.read()).decode()
        return jsonify({
            'success': True,
            'type': 'image',
            'mime': mime,
            'data': b64,
        })

    # PDF
    if ext == '.pdf':
        return jsonify({
            'success': True,
            'type': 'pdf',
            'url': f'/api/serve_file?path={file_path}',
        })

    # 文本类
    text_exts = ('.txt', '.md', '.csv', '.json', '.xml', '.html', '.css',
                 '.js', '.py', '.java', '.c', '.cpp', '.h', '.log', '.ini',
                 '.cfg', '.yaml', '.yml', '.toml')
    if ext in text_exts:
        try:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read(50000)
            return jsonify({'success': True, 'type': 'text', 'content': content})
        except Exception:
            pass

    # Word文档 - 读取文本
    if ext in ('.docx',):
        try:
            from docx import Document
            doc = Document(file_path)
            text = '\n'.join([p.text for p in doc.paragraphs])
            return jsonify({'success': True, 'type': 'text', 'content': text[:50000]})
        except Exception:
            pass

    return jsonify({
        'success': True,
        'type': 'unsupported',
        'message': f'不支持预览此类型文件 ({ext})，文件大小: {size/1024:.1f}KB',
    })


@app.route('/api/serve_file')
def serve_file():
    """提供文件下载/查看"""
    path = request.args.get('path', '')
    if not path or not os.path.exists(path):
        return 'File not found', 404
    directory = os.path.dirname(path)
    filename = os.path.basename(path)
    return send_from_directory(directory, filename)


@app.route('/api/check_structure', methods=['POST'])
def check_structure():
    """智能检查文件结构 - 识别课程、检查完整性、报告缺失/多余/重复"""
    import re
    data = request.json
    root_path = data.get('root_path', '').strip()

    if not root_path or not os.path.isdir(root_path):
        return jsonify({'success': False, 'message': '路径不存在或无效'}), 400

    # ---- 递归扫描统计 ----
    total_folders = 0
    total_files = 0

    def count_all(path):
        nonlocal total_folders, total_files
        try:
            for entry in os.listdir(path):
                full = os.path.join(path, entry)
                if os.path.isdir(full):
                    total_folders += 1
                    count_all(full)
                else:
                    total_files += 1
        except PermissionError:
            pass

    count_all(root_path)

    # ---- 发现课程（三级文件夹） ----
    # 结构: root / 二级(学期) / 三级(课程) / 四级(ZR-xx-xx) / 五级子文件夹
    # 或者 root 本身就是一级，下面直接是 二级
    # 也可能 root 就是输入的路径，需要往下递归找到 《课程名》（类型）格式的文件夹

    course_pattern = re.compile(r'《(.+?)》（(考试课|考查课|实训课|实习课)）')

    courses_found = []  # list of dicts

    def find_courses(path, depth=0):
        """递归查找符合 《课程名》（类型） 格式的文件夹"""
        try:
            entries = sorted(os.listdir(path))
        except PermissionError:
            return

        for entry in entries:
            full = os.path.join(path, entry)
            if not os.path.isdir(full):
                continue
            m = course_pattern.search(entry)
            if m:
                course_name = m.group(1)
                course_type = m.group(2)
                courses_found.append({
                    'folder_name': entry,
                    'path': full,
                    'course_name': course_name,
                    'course_type': course_type,
                })
            else:
                # 继续往下找，但限制深度防止太深
                if depth < 5:
                    find_courses(full, depth + 1)

    find_courses(root_path)

    # ---- 按课程类型统计 ----
    type_count = {'考试课': 0, '考查课': 0, '实训课': 0, '实习课': 0}
    type_courses = {'考试课': [], '考查课': [], '实训课': [], '实习课': []}
    for c in courses_found:
        ct = c['course_type']
        type_count[ct] = type_count.get(ct, 0) + 1
        type_courses[ct].append(c['course_name'])

    # ---- 逐课程检查 ----
    course_reports = []

    for c in courses_found:
        course_path = c['path']
        course_type = c['course_type']
        course_name = c['course_name']
        expected_subs = COURSE_TYPE_MAP.get(course_type, [])
        expected_numbered = [f"{i+1}. {name}" for i, name in enumerate(expected_subs)]

        # 找到四级文件夹（ZR-xx-xx），如果没有就直接在课程文件夹下找子文件夹
        level4_dirs = []
        try:
            for entry in sorted(os.listdir(course_path)):
                full = os.path.join(course_path, entry)
                if os.path.isdir(full):
                    level4_dirs.append((entry, full))
        except PermissionError:
            pass

        # 如果有四级文件夹，进入四级文件夹检查五级
        # 如果没有四级，则直接在课程文件夹下检查
        if level4_dirs:
            scan_root = level4_dirs[0][1]  # 取第一个四级文件夹
        else:
            scan_root = course_path

        # 获取实际存在的子文件夹
        actual_subs = []
        try:
            for entry in sorted(os.listdir(scan_root)):
                if os.path.isdir(os.path.join(scan_root, entry)):
                    actual_subs.append(entry)
        except PermissionError:
            pass

        # 分析每个子文件夹
        sub_reports = []
        matched_actual = set()

        for i, expected_name in enumerate(expected_subs):
            expected_full = f"{i+1}. {expected_name}"
            # 尝试匹配：精确匹配带序号的名称，或者模糊匹配不带序号的名称
            found_folder = None
            found_path = None
            for actual in actual_subs:
                if actual == expected_full:
                    found_folder = actual
                    found_path = os.path.join(scan_root, actual)
                    break
                # 模糊匹配：去掉序号后比较核心名称
                actual_core = re.sub(r'^\d+\.\s*', '', actual)
                if actual_core == expected_name:
                    found_folder = actual
                    found_path = os.path.join(scan_root, actual)
                    break

            if found_folder:
                matched_actual.add(found_folder)
                # 检查文件夹中的文件
                files_in_folder = []
                try:
                    for f in sorted(os.listdir(found_path)):
                        fp = os.path.join(found_path, f)
                        if os.path.isfile(fp):
                            size = os.path.getsize(fp)
                            files_in_folder.append({
                                'name': f,
                                'size': size,
                                'path': fp,
                            })
                except PermissionError:
                    pass

                # 检查是否有重复文件（同名不同后缀或完全同名带括号）
                duplicates = []
                name_bases = {}
                for fi in files_in_folder:
                    base = os.path.splitext(fi['name'])[0]
                    # 去掉末尾的(1)(2)等
                    clean_base = re.sub(r'\(\d+\)$', '', base).strip()
                    if clean_base not in name_bases:
                        name_bases[clean_base] = []
                    name_bases[clean_base].append(fi['name'])
                for base, names in name_bases.items():
                    if len(names) > 1:
                        duplicates.append(names)

                status = 'ok' if files_in_folder else 'empty'
                sub_reports.append({
                    'expected': expected_full,
                    'actual_folder': found_folder,
                    'folder_path': found_path,
                    'status': status,
                    'file_count': len(files_in_folder),
                    'files': files_in_folder,
                    'duplicates': duplicates,
                    'naming_correct': found_folder == expected_full,
                    'actual_name': found_folder,
                })
            else:
                # 缺失的文件夹：给出应该创建的路径
                should_be_path = os.path.join(scan_root, expected_full)
                sub_reports.append({
                    'expected': expected_full,
                    'actual_folder': None,
                    'folder_path': should_be_path,
                    'status': 'missing',
                    'file_count': 0,
                    'files': [],
                    'duplicates': [],
                    'naming_correct': False,
                    'actual_name': None,
                })

        # 检查多余的文件夹（不在预期列表中的）
        extra_folders_raw = [a for a in actual_subs if a not in matched_actual]

        # 收集缺失的标准文件夹名称（用于前端下拉匹配）
        missing_standards = [s['expected'] for s in sub_reports if s['status'] == 'missing']

        # 构建多余文件夹的详细信息（含内部文件）
        extra_folders_detail = []
        for ef in extra_folders_raw:
            ef_path = os.path.join(scan_root, ef)
            ef_files = []
            try:
                for f in sorted(os.listdir(ef_path)):
                    fp = os.path.join(ef_path, f)
                    if os.path.isfile(fp):
                        ef_files.append({
                            'name': f,
                            'size': os.path.getsize(fp),
                            'path': fp,
                        })
            except PermissionError:
                pass
            extra_folders_detail.append({
                'name': ef,
                'path': ef_path,
                'file_count': len(ef_files),
                'files': ef_files,
            })

        # 课程总体状态
        missing_count = sum(1 for s in sub_reports if s['status'] == 'missing')
        empty_count = sum(1 for s in sub_reports if s['status'] == 'empty')
        ok_count = sum(1 for s in sub_reports if s['status'] == 'ok')
        naming_issues = sum(1 for s in sub_reports if s['actual_folder'] and not s['naming_correct'])
        has_duplicates = any(s['duplicates'] for s in sub_reports)

        if missing_count == 0 and empty_count == 0 and not extra_folders_detail and naming_issues == 0 and not has_duplicates:
            overall_status = 'perfect'
        elif missing_count == 0 and empty_count == 0:
            overall_status = 'minor_issues'
        elif missing_count > 0 or empty_count > 0:
            overall_status = 'has_problems'
        else:
            overall_status = 'has_problems'

        course_reports.append({
            'course_name': course_name,
            'course_type': course_type,
            'folder_name': c['folder_name'],
            'path': c['path'],
            'scan_root': scan_root,
            'expected_count': len(expected_subs),
            'missing_count': missing_count,
            'empty_count': empty_count,
            'ok_count': ok_count,
            'naming_issues': naming_issues,
            'has_duplicates': has_duplicates,
            'extra_folders': extra_folders_detail,
            'missing_standards': missing_standards,
            'sub_reports': sub_reports,
            'overall_status': overall_status,
        })

    # ---- 汇总 ----
    all_perfect = all(cr['overall_status'] == 'perfect' for cr in course_reports)

    return jsonify({
        'success': True,
        'summary': {
            'total_courses': len(courses_found),
            'type_count': type_count,
            'type_courses': type_courses,
            'total_folders': total_folders,
            'total_files': total_files,
            'all_perfect': all_perfect,
        },
        'course_reports': course_reports,
    })


@app.route('/api/batch_upload', methods=['POST'])
def batch_upload():
    """批量上传文件"""
    files = request.files.getlist('files')
    target_dir = request.form.get('target_dir', '').strip()
    custom_names = request.form.get('custom_names', '').strip()

    if not files or not target_dir:
        return jsonify({'success': False, 'message': '缺少文件或目标路径'}), 400

    os.makedirs(target_dir, exist_ok=True)

    name_map = {}
    if custom_names:
        try:
            name_map = json.loads(custom_names)
        except json.JSONDecodeError:
            pass

    results = []
    for file in files:
        if not file.filename:
            continue
        if file.filename in name_map and name_map[file.filename]:
            ext = os.path.splitext(file.filename)[1]
            filename = name_map[file.filename] + ext
        else:
            filename = file.filename

        save_path = os.path.join(target_dir, filename)
        if os.path.exists(save_path):
            base, ext = os.path.splitext(filename)
            counter = 1
            while os.path.exists(save_path):
                save_path = os.path.join(target_dir, f"{base}({counter}){ext}")
                counter += 1

        file.save(save_path)
        results.append({'original': file.filename, 'saved_as': os.path.basename(save_path)})

    return jsonify({'success': True, 'message': f'成功上传 {len(results)} 个文件', 'files': results})


# ============================================================
# 自定义模板 CRUD
# ============================================================
TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates_data')
os.makedirs(TEMPLATES_DIR, exist_ok=True)


@app.route('/api/templates', methods=['GET'])
def list_templates():
    """列出所有保存的模板"""
    templates = []
    for fn in sorted(os.listdir(TEMPLATES_DIR)):
        if fn.endswith('.json'):
            try:
                with open(os.path.join(TEMPLATES_DIR, fn), 'r', encoding='utf-8') as f:
                    data = json.load(f)
                templates.append({
                    'id': fn[:-5],
                    'name': data.get('name', fn[:-5]),
                    'layer_count': len(data.get('layers', [])),
                })
            except Exception:
                pass
    return jsonify({'success': True, 'templates': templates})


@app.route('/api/templates/<tpl_id>', methods=['GET'])
def get_template(tpl_id):
    """获取模板详情"""
    path = os.path.join(TEMPLATES_DIR, tpl_id + '.json')
    if not os.path.exists(path):
        return jsonify({'success': False, 'message': '模板不存在'}), 404
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return jsonify({'success': True, 'template': data})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/templates', methods=['POST'])
def save_template():
    """保存模板"""
    data = request.json
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'success': False, 'message': '模板名称不能为空'}), 400

    import re
    tpl_id = re.sub(r'[^\w\u4e00-\u9fff-]', '_', name)
    path = os.path.join(TEMPLATES_DIR, tpl_id + '.json')

    try:
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return jsonify({'success': True, 'message': '模板保存成功', 'id': tpl_id})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/templates/<tpl_id>', methods=['DELETE'])
def delete_template(tpl_id):
    """删除模板"""
    path = os.path.join(TEMPLATES_DIR, tpl_id + '.json')
    if os.path.exists(path):
        os.remove(path)
    return jsonify({'success': True, 'message': '模板已删除'})


@app.route('/api/build_custom', methods=['POST'])
def build_custom():
    """根据自定义层级结构创建文件夹"""
    data = request.json
    base_path = data.get('base_path', '').strip()
    layers = data.get('layers', [])

    if not base_path:
        return jsonify({'success': False, 'message': '根路径不能为空'}), 400
    if not layers:
        return jsonify({'success': False, 'message': '至少需要一级目录'}), 400

    created_paths = []

    def build_recursive(parent_path, nodes):
        for node in nodes:
            name = node.get('name', '').strip()
            if not name:
                continue
            folder_path = os.path.join(parent_path, name)
            os.makedirs(folder_path, exist_ok=True)
            created_paths.append(folder_path)
            children = node.get('children', [])
            if children:
                build_recursive(folder_path, children)

    try:
        build_recursive(base_path, layers)
        return jsonify({
            'success': True,
            'message': f'成功创建 {len(created_paths)} 个文件夹',
            'paths': created_paths,
            'root': os.path.join(base_path, layers[0]['name']) if layers else base_path,
        })
    except Exception as e:
        return jsonify({'success': False, 'message': f'创建失败: {str(e)}'}), 500


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
