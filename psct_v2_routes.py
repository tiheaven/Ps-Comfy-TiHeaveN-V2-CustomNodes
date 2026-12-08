"""`/ps-comfy-tiheaven/v2/*` 路由实现。

约定见 docs/02-api.md：路由前缀只带主版本，2.x 内只增不改。
文件级读写删移交给 ComfyUI 原生的 /userdata；这里只实现目录级与编排级能力。
"""

import base64
import functools
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import time
import unicodedata
import zipfile
from urllib.parse import quote, unquote

from aiohttp import web

import psct_v2_logs as logs
import psct_v2_meta as meta_mod
import psct_v2_paths as paths
import psct_v2_prefs as prefs_mod
import psct_v2_plugin as plugin_mod
import psct_v2_presets as presets_mod
import psct_v2_prompt_history as prompt_history
import psct_v2_thumb as thumb

PREFIX = "/ps-comfy-tiheaven/v2"
PLUGIN_MIN_VERSION = "2.0.0"
LOCALE_PATTERN = re.compile(r"^[A-Za-z0-9_]{2,16}$")

_LOGGER = None


def _logger():
    global _LOGGER
    if _LOGGER is None:
        import logging

        _LOGGER = logging.getLogger("psct")
    return _LOGGER


def notify_tree_changed(reason=""):
    """通知已连接的 UXP 客户端工作流树发生变化。"""
    try:
        from server import PromptServer

        PromptServer.instance.send_sync(
            "psct.tree_changed",
            {"reason": str(reason or ""), "ts": time.time()},
        )
    except Exception as error:
        _logger().debug("发送工作流树变更事件失败: %s", error)


def notify_param_order(category, name, node_ids, source=""):
    """通知 UXP 重新排列当前工作流的开放参数，不改变参数值。"""
    try:
        from server import PromptServer

        PromptServer.instance.send_sync(
            "psct.param_order",
            {
                "category": str(category or ""),
                "name": str(name or ""),
                "nodeIds": [str(item) for item in (node_ids or [])],
                "source": str(source or ""),
                "ts": time.time(),
            },
        )
    except Exception as error:
        _logger().debug("发送开放参数顺序事件失败: %s", error)


def _log(level, message, **data):
    """写统一日志（source=node）；日志失败不影响主流程。"""
    logs.write("node", level, message, data or None)


def _ok(**payload):
    return web.json_response({"ok": True, **payload})


def _fail(error):
    return web.json_response(
        {
            "ok": False,
            "code": error.code,
            "message": error.message,
            "detail": error.detail,
        },
        status=error.status,
    )


def _endpoint(handler):
    @functools.wraps(handler)
    async def wrapper(request):
        try:
            return await handler(request)
        except meta_mod.ApiError as error:
            _logger().warning("[PSCT] %s 失败：%s", request.path, error.message)
            _log(
                "warn",
                f"{request.method} {request.path} 失败：{error.message}",
                code=error.code,
                detail=error.detail,
            )
            return _fail(error)
        except (ValueError, FileNotFoundError, NotADirectoryError) as error:
            return _fail(meta_mod.ApiError(400, "bad_request", str(error)))
        except Exception as error:  # 未预期异常也返回结构化错误，避免 PS 端拿到 HTML
            _logger().exception("处理 %s 失败", request.path)
            _log("error", f"{request.method} {request.path} 异常", error=str(error)[:500])
            return _fail(meta_mod.ApiError(500, "internal_error", f"{type(error).__name__}: {error}"))

    return wrapper


async def _json_body(request):
    try:
        body = await request.json()
    except Exception as error:
        raise meta_mod.ApiError(400, "invalid_json", f"请求体不是合法 JSON：{error}")
    if not isinstance(body, dict):
        raise meta_mod.ApiError(400, "invalid_json", "请求体必须是 JSON 对象")
    return body


WORKFLOW_KEYS = ("ui", "api")


def _workflow_paths(category, name):
    return meta_mod.psapi_paths(category, name)


def _workflow_exists(files):
    return any(os.path.isfile(files[key]) for key in WORKFLOW_KEYS)


def _move_workflow_files(source, target, keys, overwrite=False):
    moved = []
    moved_keys = []
    for key in keys:
        if not os.path.isfile(source[key]):
            continue
        if os.path.exists(target[key]) and not overwrite:
            raise meta_mod.ApiError(409, "target_exists", f"目标已存在：{os.path.basename(target[key])}")
        shutil.move(source[key], target[key])
        moved.append(os.path.basename(target[key]))
        moved_keys.append(key)
    return moved, moved_keys


def _update_psapi_source(files):
    if not os.path.isfile(files["api"]) or not os.path.isfile(files["ui"]):
        return
    try:
        with open(files["api"], "r", encoding="utf-8") as handle:
            document = json.load(handle)
        meta = document.setdefault("meta", {})
        workflow = meta.get("workflow")
        if isinstance(workflow, dict):
            workflow.pop("displayName", None)
        source = meta.setdefault("source", {})
        source["uiFile"] = os.path.basename(files["ui"])
        source["uiMtime"] = os.path.getmtime(files["ui"])
        paths.atomic_write_json(files["api"], document, make_backup=False)
    except Exception as error:
        _log("warn", "更新 psapi 的 uiFile 失败", name=os.path.basename(files["api"]), error=str(error)[:300])


def _copy_workflow_files(source, target):
    copied = []
    try:
        for key in WORKFLOW_KEYS:
            if not os.path.isfile(source[key]):
                continue
            shutil.copy2(source[key], target[key])
            copied.append(os.path.basename(target[key]))
        if os.path.isfile(target["api"]):
            with open(target["api"], "r", encoding="utf-8") as handle:
                document = json.load(handle)
            meta = document.setdefault("meta", {})
            workflow = meta.get("workflow")
            if isinstance(workflow, dict):
                workflow.pop("displayName", None)
            if os.path.isfile(target["ui"]):
                source_meta = meta.setdefault("source", {})
                source_meta["uiFile"] = os.path.basename(target["ui"])
                source_meta["uiMtime"] = os.path.getmtime(target["ui"])
            paths.atomic_write_json(target["api"], document, make_backup=False)
    except Exception:
        for path in (target["ui"], target["api"]):
            if os.path.isfile(path):
                try:
                    os.remove(path)
                except OSError:
                    pass
        raise
    return copied


def _delete_workflow_files(category, name, with_backup):
    directory = paths.safe_path(category)
    files = _workflow_paths(category, name)
    removed = []
    for path in (files["ui"], files["api"]):
        if paths.remove_file(path):
            removed.append(f"{category}/{os.path.basename(path)}")
    if with_backup and os.path.isdir(directory):
        for entry in os.scandir(directory):
            if not entry.is_file() or ".bak-" not in entry.name:
                continue
            if entry.name.startswith(name + ".") or entry.name.startswith(paths.API_PREFIX + name + "."):
                os.remove(entry.path)
                removed.append(f"{category}/{entry.name}")
    return removed


def _read_disk_node_version():
    """从 pyproject.toml 的 [project] 块里读取磁盘上的节点版本。"""
    toml_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pyproject.toml")
    try:
        in_project = False
        with open(toml_path, "r", encoding="utf-8") as handle:
            for raw in handle:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("[project]"):
                    in_project = True
                    continue
                if line.startswith("[") and in_project:
                    break
                if in_project and line.lower().startswith("version"):
                    value = line.split("=", 1)[-1]
                    value = value.split("#", 1)[0].strip().strip("'\"")
                    if value:
                        return value
    except OSError:
        pass
    return "0.0.0"


# ComfyUI 启动并导入节点时读取一次；本次进程内保持不变，代表实际加载的版本。
NODE_LOADED_VERSION = _read_disk_node_version()


def node_version():
    """返回本次 ComfyUI 启动时加载的节点版本。"""
    return NODE_LOADED_VERSION


def disk_node_version():
    """实时读取 pyproject.toml 的节点版本，用于判断是否需要重启 ComfyUI。"""
    return _read_disk_node_version()


def available_locales():
    locale_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales")
    if not os.path.isdir(locale_dir):
        return []
    return sorted(
        os.path.splitext(entry.name)[0]
        for entry in os.scandir(locale_dir)
        if entry.is_file() and entry.name.endswith(".json")
    )


@_endpoint
async def handle_info(request):
    return _ok(
        api=2,
        schema=meta_mod.SCHEMA,
        node=node_version(),
        nodeLoadedVersion=node_version(),
        nodeDiskVersion=disk_node_version(),
        nodeRestartRequired=disk_node_version() != node_version(),
        minPlugin=PLUGIN_MIN_VERSION,
        workflowRoot=paths.ROOT_NAME,
        defaultCategory=paths.DEFAULT_CATEGORY,
        capabilities=["tree", "mkdir", "rmdir", "export", "move", "delete", "thumb", "locales"],
        locales=available_locales(),
    )


@_endpoint
async def handle_tree(request):
    include_ui = request.query.get("ui", "false").lower() == "true"
    categories = []
    for category in prefs_mod.ordered_categories(paths.list_categories()):
        entries = {}
        directory = paths.safe_path(category)
        for entry in os.scandir(directory):
            if not entry.is_file():
                continue
            name = entry.name
            if name.endswith(paths.API_SUFFIX) and name.startswith(paths.API_PREFIX):
                base, kind = paths.api_stem(name), "api"
            elif name.endswith(paths.UI_SUFFIX):
                base, kind = name[: -len(paths.UI_SUFFIX)], "ui"
            else:
                continue
            record = entries.setdefault(base, {"name": base})
            stat = entry.stat()
            if kind == "api":
                record["hasApi"] = True
                record["apiMtime"] = stat.st_mtime
                record["size"] = stat.st_size
            else:
                record["hasUi"] = True
                record["uiMtime"] = stat.st_mtime
                if "size" not in record:
                    record["size"] = stat.st_size

        workflows = []
        for base, record in entries.items():
            # .json 是工作流主体；只有孤立 .psapi 的条目不再显示
            if not record.get("hasUi"):
                continue
            info = paths.parse_workflow_name(base)
            tip = ""
            has_key = False
            workflow_key = ""
            if record.get("hasApi"):
                try:
                    meta_doc, _prompt = meta_mod.read_psapi(
                        os.path.join(directory, paths.api_filename(base))
                    )
                    tip = str((meta_doc.get("workflow") or {}).get("tip") or "")
                    workflow_key = str(meta_doc.get("key") or "").strip()
                    has_key = bool(workflow_key)
                except Exception:
                    tip = ""
                    has_key = False
                    workflow_key = ""
            api_mtime = record.get("apiMtime")
            ui_mtime = record.get("uiMtime")
            item = {
                "name": base,
                "key": workflow_key,
                "displayName": info["displayName"],
                "order": info["order"],
                "tip": tip,
                "hasApi": bool(record.get("hasApi")),
                "hasKey": bool(has_key),
                "hasUi": bool(record.get("hasUi")),
                "size": record.get("size") or 0,
                "mtime": max(filter(None, [api_mtime, ui_mtime]), default=None),
                "exportedAt": paths.timestamp_iso(api_mtime) if api_mtime else None,
                "stale": meta_mod.is_stale(ui_mtime, api_mtime),
            }
            if include_ui:
                item["uiMtime"] = ui_mtime
                item["apiMtime"] = api_mtime
            workflows.append(item)

        if workflows:
            ordered_names = prefs_mod.ordered_workflows(category, [row["name"] for row in workflows])
            by_name = {row["name"]: row for row in workflows}
            workflows = [by_name[name] for name in ordered_names if name in by_name]
        categories.append({"name": category, "workflows": workflows})

    if not categories:
        paths.ensure_category(paths.DEFAULT_CATEGORY)
        categories = [{"name": paths.DEFAULT_CATEGORY, "workflows": []}]

    return _ok(root=paths.ROOT_NAME, categories=categories)


@_endpoint
async def handle_order(request):
    body = await _json_body(request)
    kind = str(body.get("kind") or "").strip()

    if kind == "reorder_categories":
        order = body.get("order") or []
        if not prefs_mod.set_category_order(order):
            raise meta_mod.ApiError(409, "order_mismatch", "分组列表已变化，请刷新后重试")
        _log("debug", "重排分组顺序", order=order)
        notify_tree_changed("reorder_categories")
        return _ok(kind=kind, order=order)

    if kind == "reorder_workflows":
        category = paths.sanitize_category(body.get("category"))
        order = body.get("order") or []
        if not prefs_mod.set_workflow_order(category, order):
            raise meta_mod.ApiError(409, "order_mismatch", "工作流列表已变化，请刷新后重试")
        _log("debug", "重排工作流顺序", category=category, order=order)
        notify_tree_changed("reorder_workflows")
        return _ok(kind=kind, category=category, order=order)

    direction = str(body.get("direction") or "").strip().lower()
    if direction not in ("up", "down"):
        raise meta_mod.ApiError(400, "invalid_direction", "direction 只能是 up 或 down")

    if kind == "category":
        name = paths.sanitize_category(body.get("name"))
        moved = prefs_mod.move_category(name, direction)
        _log("debug", "调整分组顺序", name=name, direction=direction, moved=moved)
    elif kind == "workflow":
        category = paths.sanitize_category(body.get("category"))
        name = paths.sanitize_name(body.get("name"), "")
        if not name:
            raise meta_mod.ApiError(400, "invalid_name", "name 不能为空")
        moved = prefs_mod.move_workflow(category, name, direction)
        _log("debug", "调整工作流顺序", category=category, name=name, direction=direction, moved=moved)
    else:
        raise meta_mod.ApiError(
            400,
            "invalid_kind",
            "kind 只能是 category、workflow、reorder_categories 或 reorder_workflows",
        )

    if not moved:
        raise meta_mod.ApiError(409, "order_noop", "已经到边界，无法继续移动")
    notify_tree_changed("move_order")
    return _ok(kind=kind, direction=direction)


@_endpoint
async def handle_mkdir(request):
    body = await _json_body(request)
    category = paths.sanitize_category(body.get("category"))
    rename_from = body.get("renameFrom")

    if rename_from:
        source_name = paths.sanitize_category(rename_from)
        source = paths.safe_path(source_name)
        target = paths.safe_path(category)
        if not os.path.isdir(source):
            raise meta_mod.ApiError(404, "category_not_found", f"分类不存在：{source_name}")
        if os.path.exists(target):
            raise meta_mod.ApiError(409, "duplicate_category", f"分类已存在：{category}")
        os.rename(source, target)
        prefs_mod.rename_category(source_name, category)
        _log("info", "重命名分类", from_=source_name, to=category)
        notify_tree_changed("rename_category")
        return _ok(category=category, renamedFrom=source_name)

    target = paths.safe_path(category)
    if os.path.exists(target):
        raise meta_mod.ApiError(409, "duplicate_category", f"分类已存在：{category}")
    os.makedirs(target, exist_ok=True)
    prefs_mod.append_category(category)
    _log("info", "新建分类", category=category)
    notify_tree_changed("mkdir_category")
    return _ok(category=category)


@_endpoint
async def handle_rmdir(request):
    body = await _json_body(request)
    category = paths.sanitize_category(body.get("category"))
    recursive = bool(body.get("recursive"))
    confirm = bool(body.get("confirm"))

    if category == paths.DEFAULT_CATEGORY:
        raise meta_mod.ApiError(403, "protected_category", f"{paths.DEFAULT_CATEGORY} 分类不允许删除")
    target = paths.safe_path(category)
    if not os.path.isdir(target):
        raise meta_mod.ApiError(404, "category_not_found", f"分类不存在：{category}")
    if not confirm:
        raise meta_mod.ApiError(400, "confirm_required", "删除分类需要 confirm=true")
    remaining = os.listdir(target)
    if remaining and not recursive:
        raise meta_mod.ApiError(409, "category_not_empty", f"分类非空（{len(remaining)} 项）", {"count": len(remaining)})

    if recursive:
        shutil.rmtree(target)
    else:
        os.rmdir(target)
    prefs_mod.remove_category(category)
    notify_tree_changed("rmdir_category")
    return _ok(category=category, recursive=recursive)


@_endpoint
async def handle_plugin_status(request):
    return _ok(**plugin_mod.snapshot())


@_endpoint
async def handle_plugin_report(request):
    body = await _json_body(request)
    if not isinstance(body, dict):
        body = {}
    try:
        body["ip"] = request.remote or ""
    except Exception:
        body["ip"] = ""
    plugin_mod.update(body)
    return _ok(**plugin_mod.snapshot())


@_endpoint
async def handle_meta_read(request):
    category = paths.sanitize_category(request.query.get("category"))
    name = paths.sanitize_name(request.query.get("name"), "")
    if not name:
        raise meta_mod.ApiError(400, "invalid_name", "name 不能为空")
    targets = meta_mod.psapi_paths(category, name)
    if not os.path.isfile(targets["api"]):
        raise meta_mod.ApiError(404, "meta_not_found", f"没有 API 版本：{category}/{name}")
    try:
        with open(targets["api"], "r", encoding="utf-8") as handle:
            document = json.load(handle)
    except Exception as error:
        raise meta_mod.ApiError(500, "invalid_meta", f"读取 API 版本失败：{error}")
    params = (document.get("meta") or {}).get("params") or []
    node_ids = []
    rows = []
    for row in params:
        if not isinstance(row, dict):
            continue
        node_id = str(row.get("nodeId") or "")
        if not node_id:
            continue
        node_ids.append(node_id)
        rows.append({"nodeId": node_id, "displayTitle": row.get("displayTitle") or node_id})
    workflow = (document.get("meta") or {}).get("workflow") or {}
    return _ok(
        category=category,
        name=name,
        nodeIds=node_ids,
        params=rows,
        tip=workflow.get("tip") or "",
        defaultPresetSuffix=workflow.get("defaultPresetSuffix") or "",
    )


@_endpoint
async def handle_meta_param_order(request):
    body = await _json_body(request)
    category = paths.sanitize_category(body.get("category"))
    name = paths.sanitize_name(body.get("name"), "")
    if not name:
        raise meta_mod.ApiError(400, "invalid_name", "name 不能为空")
    order = body.get("order")
    if not isinstance(order, list):
        raise meta_mod.ApiError(400, "invalid_order", "order 必须是数组")
    targets = meta_mod.psapi_paths(category, name)
    if not os.path.isfile(targets["api"]):
        raise meta_mod.ApiError(404, "meta_not_found", f"没有 API 版本：{category}/{name}")
    with open(targets["api"], "r", encoding="utf-8") as handle:
        document = json.load(handle)
    meta = document.get("meta") or {}
    params = meta.get("params") or []
    by_id = {}
    for row in params:
        if isinstance(row, dict):
            by_id[str(row.get("nodeId") or "")] = row
    ordered = []
    for item in order:
        node_id = str(item)
        row = by_id.pop(node_id, None)
        if row is not None:
            ordered.append(row)
    # 未出现在 order 里的参数组保持原顺序追加
    for row in params:
        node_id = str((row or {}).get("nodeId") or "")
        if node_id in by_id:
            ordered.append(row)
            by_id.pop(node_id, None)
    for index, row in enumerate(ordered):
        if isinstance(row, dict):
            row["order"] = index
    meta["params"] = ordered
    document["meta"] = meta
    paths.atomic_write_json(targets["api"], document, make_backup=False)
    node_ids = [str(row.get("nodeId")) for row in ordered if isinstance(row, dict)]
    _log("debug", "调整参数节点顺序", category=category, name=name, order=node_ids)
    notify_param_order(category, name, node_ids, "drag")
    return _ok(category=category, name=name, nodeIds=node_ids)


@_endpoint
async def handle_export(request):
    body = await _json_body(request)
    category = paths.ensure_category(body.get("category"))
    name = paths.sanitize_name(body.get("name"), "")
    if not name:
        raise meta_mod.ApiError(400, "invalid_name", "工作流名称不能为空")

    workflow = body.get("workflow")
    prompt = body.get("prompt")
    # writeUi=false：前端刚保存过 .json，这里只更新 .psapi，绝不覆盖 UI 文件
    write_ui = body.get("writeUi", True) is not False
    if write_ui:
        if not isinstance(workflow, dict) or not isinstance(workflow.get("nodes"), list):
            raise meta_mod.ApiError(400, "invalid_workflow", "workflow 必须是画布序列化结果")
    if not isinstance(prompt, dict) or not prompt:
        raise meta_mod.ApiError(400, "invalid_prompt", "prompt 必须是 API 格式对象")

    normalized = meta_mod.normalize_meta(body.get("meta") or {}, prompt)
    targets = meta_mod.psapi_paths(category, name)
    existing_key = ""
    if os.path.isfile(targets["api"]):
        try:
            old_meta, _ = meta_mod.read_psapi(targets["api"])
            existing_key = str(old_meta.get("key") or "")
        except Exception:
            existing_key = ""
    preferred_key = str(normalized.get("key") or existing_key or "")
    new_key = presets_mod.ensure_key(preferred_key, exclude=targets["api"])
    if existing_key and existing_key != new_key:
        presets_mod.migrate(existing_key, new_key)
    normalized["key"] = new_key
    overwrite = body.get("overwrite", True)
    if not overwrite and (os.path.exists(targets["ui"]) or os.path.exists(targets["api"])):
        raise meta_mod.ApiError(409, "target_exists", f"工作流已存在：{category}/{name}")
    if not write_ui and not os.path.isfile(targets["ui"]):
        raise meta_mod.ApiError(404, "ui_missing", f"UI 工作流不存在：{category}/{name}.json")

    # 写之前判断是否已存在；面板会显式传 update（按“当前路径是否在插件目录”判定）
    already_exists = os.path.exists(targets["api"]) or (write_ui and os.path.exists(targets["ui"]))
    update_flag = body.get("update")
    is_update = update_flag if isinstance(update_flag, bool) else already_exists

    # 导出/保存不再生成 .bak 备份（文件太多太乱，用户要求）
    ui_backup = (
        paths.atomic_write_json(targets["ui"], workflow, make_backup=False) if write_ui else None
    )
    try:
        ui_mtime = os.path.getmtime(targets["ui"])
        document = meta_mod.build_psapi(
            normalized,
            prompt,
            ui_filename=os.path.basename(targets["ui"]),
            ui_mtime=ui_mtime,
            node_version=node_version(),
            exported_at=paths.timestamp_iso(time.time()),
        )
        api_backup = paths.atomic_write_json(targets["api"], document, make_backup=False)
    except Exception:
        # psapi 写失败时把 UI 文件回滚到备份，避免留下半套文件
        if ui_backup:
            shutil.copy2(os.path.join(os.path.dirname(targets["ui"]), ui_backup), targets["ui"])
        raise

    prefs_mod.append_category(category)
    prefs_mod.append_workflow(category, name)

    action = "已更新" if is_update else "已保存"
    active_param_count = len(
        [row for row in normalized["params"] if not row.get("ignored")]
    )
    _logger().info(
        "[PSCT] %s %s/%s 到 Photoshop 插件端（开放参数节点 %d 个）",
        action,
        category,
        name,
        active_param_count,
    )
    _log(
        "info",
        f"{action}工作流到 Photoshop 插件端",
        category=category,
        name=name,
        updated=is_update,
        writeUi=write_ui,
        params=len(normalized["params"]),
    )
    export_node_ids = [
        str(row.get("nodeId"))
        for row in normalized["params"]
        if not row.get("ignored")
    ]
    notify_param_order(category, name, export_node_ids, "save")
    notify_tree_changed("export")
    return _ok(
        category=category,
        name=name,
        uiFile=f"{category}/{os.path.basename(targets['ui'])}",
        apiFile=f"{category}/{os.path.basename(targets['api'])}",
        writeUi=write_ui,
        uiBackup=ui_backup,
        apiBackup=api_backup,
        params=len(normalized["params"]),
    )


@_endpoint
async def handle_move(request):
    body = await _json_body(request)
    source = body.get("from") or {}
    target = body.get("to") or {}
    src_category = paths.sanitize_category(source.get("category"))
    src_name = paths.sanitize_name(source.get("name"), "")
    dst_category = paths.ensure_category(target.get("category") or src_category)
    dst_name = paths.sanitize_name(target.get("name") or src_name, "")
    overwrite = bool(body.get("overwrite"))

    if not src_name or not dst_name:
        raise meta_mod.ApiError(400, "invalid_name", "源名称与目标名称都不能为空")
    if src_category == dst_category and src_name == dst_name:
        raise meta_mod.ApiError(400, "noop", "源与目标相同")

    requested = body.get("files")
    keys = ["ui", "api"]
    if isinstance(requested, list) and requested:
        keys = [key for key in ("ui", "api") if key in requested]
        if not keys:
            raise meta_mod.ApiError(400, "invalid_files", "files 只能是 ui / api")

    source_files = _workflow_paths(src_category, src_name)
    target_files = _workflow_paths(dst_category, dst_name)
    moved, moved_keys = _move_workflow_files(source_files, target_files, keys, overwrite)
    if not moved:
        raise meta_mod.ApiError(404, "workflow_not_found", f"工作流不存在：{src_category}/{src_name}")

    if "api" in moved_keys and os.path.isfile(target_files["ui"]):
        _update_psapi_source(target_files)

    prefs_mod.append_category(dst_category)
    prefs_mod.append_workflow(dst_category, dst_name)
    if src_category != dst_category or src_name != dst_name:
        prefs_mod.remove_workflow(src_category, src_name)
    _log("info", "移动工作流", from_=f"{src_category}/{src_name}", to=f"{dst_category}/{dst_name}", files=moved)
    notify_tree_changed("move_workflow")
    return _ok(category=dst_category, name=dst_name, moved=moved)


@_endpoint
async def handle_copy(request):
    body = await _json_body(request)
    category = paths.sanitize_category(body.get("category"))
    name = paths.sanitize_name(body.get("name"), "")
    new_name = paths.sanitize_name(body.get("newName"), "")
    if not name or not new_name:
        raise meta_mod.ApiError(400, "invalid_name", "源名称与新名称都不能为空")
    if name == new_name:
        raise meta_mod.ApiError(400, "invalid_name", "新名称不能与源名称相同")

    source_files = _workflow_paths(category, name)
    target_files = _workflow_paths(category, new_name)
    if not _workflow_exists(source_files):
        raise meta_mod.ApiError(404, "workflow_not_found", f"工作流不存在：{category}/{name}")
    if os.path.exists(target_files["ui"]) or os.path.exists(target_files["api"]):
        raise meta_mod.ApiError(409, "target_exists", f"目标已存在：{category}/{new_name}")

    source_key = ""
    try:
        source_meta, _ = meta_mod.read_psapi(source_files["api"])
        source_key = str(source_meta.get("key") or "")
    except Exception:
        source_key = ""
    copied = _copy_workflow_files(source_files, target_files)
    if os.path.isfile(target_files["api"]):
        try:
            copied_meta, copied_prompt = meta_mod.read_psapi(target_files["api"])
            copied_meta["key"] = presets_mod.ensure_key("", exclude=target_files["api"])
            if source_key:
                presets_mod.migrate(source_key, copied_meta["key"])
            document = meta_mod.build_psapi(
                copied_meta,
                copied_prompt,
                ui_filename=os.path.basename(target_files["ui"]),
                ui_mtime=os.path.getmtime(target_files["ui"]) if os.path.isfile(target_files["ui"]) else None,
                node_version=node_version(),
                exported_at=paths.timestamp_iso(time.time()),
            )
            paths.atomic_write_json(target_files["api"], document, make_backup=False)
        except Exception as error:
            _log("warn", "复制工作流生成新 key 失败", name=new_name, error=str(error)[:300])
    prefs_mod.append_workflow(category, new_name)
    _log("info", "复制工作流", category=category, name=name, newName=new_name, files=copied)
    notify_tree_changed("copy_workflow")
    return _ok(category=category, name=new_name, source=name, files=copied)


@_endpoint
async def handle_delete(request):
    category = paths.sanitize_category(request.query.get("category"))
    name = paths.sanitize_name(request.query.get("name"), "")
    with_backup = request.query.get("withBackup", "false").lower() == "true"
    if not name:
        raise meta_mod.ApiError(400, "invalid_name", "name 不能为空")

    workflow_key = ""
    try:
        target_files = meta_mod.psapi_paths(category, name)
        if os.path.isfile(target_files["api"]):
            old_meta, _ = meta_mod.read_psapi(target_files["api"])
            workflow_key = str(old_meta.get("key") or "").strip()
    except Exception:
        workflow_key = ""

    removed = _delete_workflow_files(category, name, with_backup)
    if not removed:
        raise meta_mod.ApiError(404, "workflow_not_found", f"工作流不存在：{category}/{name}")
    prefs_mod.remove_workflow(category, name)
    preset_removed = False
    if workflow_key and not presets_mod.key_in_use(workflow_key):
        preset_removed = presets_mod.delete_key(workflow_key)
    _log("info", "删除工作流", category=category, name=name, removed=removed, presetRemoved=preset_removed)
    notify_tree_changed("delete_workflow")
    return _ok(removed=removed, presetRemoved=preset_removed)


@_endpoint
async def handle_log_append(request):
    body = await _json_body(request)
    lines = body.get("lines")
    if not isinstance(lines, list):
        raise meta_mod.ApiError(400, "invalid_lines", "lines 必须是数组")
    source = str(body.get("source") or "panel").lower()
    if source not in ("panel", "ps"):
        source = "panel"
    written = 0
    for item in lines[:100]:
        if not isinstance(item, dict):
            continue
        logs.write(
            source,
            str(item.get("level") or "info").lower(),
            item.get("msg") or "",
            item.get("data") if isinstance(item.get("data"), dict) else None,
        )
        written += 1
    return _ok(written=written)


@_endpoint
async def handle_log_tail(request):
    limit = request.query.get("limit", "200")
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 200
    return web.Response(text=logs.tail(limit), content_type="text/plain", charset="utf-8")


@_endpoint
async def handle_logs_list(request):
    return _ok(**logs.list_files())


@_endpoint
async def handle_logs_read(request):
    name = request.query.get("name", "")
    limit = request.query.get("limit", "3000")
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 3000
    data = logs.read_file(name, limit)
    if data is None:
        raise meta_mod.ApiError(404, "log_not_found", f"日志不存在：{name}")
    return _ok(**data)


@_endpoint
async def handle_logs_delete(request):
    body = await _json_body(request)
    name = str(body.get("name") or "")
    if not logs.delete_file(name):
        raise meta_mod.ApiError(404, "log_not_found", f"日志不存在：{name}")
    return _ok(name=name)


@_endpoint
async def handle_logs_clear(request):
    body = await _json_body(request)
    if body.get("confirm") is not True:
        raise meta_mod.ApiError(400, "confirm_required", "清空日志需要确认")
    removed = logs.clear_all()
    return _ok(removed=removed)


@_endpoint
async def handle_locales(request):
    name = request.match_info.get("file", "")
    if not LOCALE_PATTERN.match(name):
        raise meta_mod.ApiError(400, "invalid_locale", "语言代码不合法")
    locale_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales")
    file_path = os.path.join(locale_dir, name + ".json")
    if not os.path.isfile(file_path):
        raise meta_mod.ApiError(404, "locale_not_found", f"语言包不存在：{name}")
    with open(file_path, "r", encoding="utf-8") as handle:
        return web.Response(text=handle.read(), content_type="application/json", charset="utf-8")


REFERENCE_IMAGE_PATTERN = re.compile(
    r"^(?P<doc>\d+)_(?:entireCanvas|(?P<layer>\d+)_layer(?:Mask)?|selection_\d+)(?:__[a-f0-9]{8})?\.png$",
    re.IGNORECASE,
)
FAVORITE_IMAGE_PATTERN = re.compile(
    r"^[^\\/:*?\"<>|]+\.(?:png|jpe?g|webp|bmp)$",
    re.IGNORECASE,
)
CLIENT_SUFFIX_PATTERN = re.compile(r"^[A-Za-z0-9]{1,16}$")


@_endpoint
async def handle_prompt_history(request):
    if request.method == "GET":
        return _ok(prompts=prompt_history.load())
    body = await _json_body(request)
    prompts = body.get("prompts")
    if not isinstance(prompts, list):
        raise meta_mod.ApiError(400, "invalid_prompts", "prompts 必须是数组")
    saved = prompt_history.save(prompts)
    _log("info", "更新最近提示词", count=len(saved))
    return _ok(prompts=saved)


@_endpoint
async def handle_keys_dedupe(request):
    repaired = presets_mod.dedupe_keys()
    if repaired is None:
        raise meta_mod.ApiError(409, "dedupe_busy", "正在修复重复 key，请稍后再试")
    if repaired:
        _log("info", "修复重复工作流 key", count=len(repaired))
    return _ok(repaired=repaired)


def _favorite_reference(value):
    """把 reference/旧平铺目录中的参考图复制到 favorite，返回 favorite 相对路径。"""
    marker = "Ps-Comfy-TiHeaveN-V2"
    raw = re.sub(r"\s*\[(?:input|output|temp)\]\s*$", "", str(value or ""), flags=re.IGNORECASE)
    raw = raw.replace("\\", "/").strip().lstrip("/")
    if raw.startswith(marker + "/"):
        rel = raw[len(marker) + 1:]
    elif raw.startswith(marker):
        rel = raw[len(marker):].lstrip("/")
    else:
        rel = raw
    parts = [part for part in rel.split("/") if part]
    if not parts or any(part in (".", "..") for part in parts):
        return ""
    if parts[0] == "temp":
        return ""
    if parts[0] not in ("reference", "favorite") and len(parts) != 1:
        return ""
    if not parts[-1].lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
        return ""

    root = os.path.abspath(os.path.join(_input_directory(), marker))
    source = os.path.abspath(os.path.join(root, *parts))
    try:
        if os.path.commonpath([root, source]) != root or not os.path.isfile(source):
            return ""
    except ValueError:
        return ""

    if parts[0] == "favorite":
        return f"{marker}/favorite/{parts[-1]}"

    favorite_dir = os.path.join(root, "favorite")
    os.makedirs(favorite_dir, exist_ok=True)
    source_name = parts[-1]
    stem, ext = os.path.splitext(source_name)
    with open(source, "rb") as handle:
        digest = hashlib.sha256(handle.read()).hexdigest()

    def same_content(path):
        try:
            if os.path.getsize(path) != os.path.getsize(source):
                return False
            with open(path, "rb") as handle:
                return hashlib.sha256(handle.read()).hexdigest() == digest
        except OSError:
            return False

    target_name = source_name
    target = os.path.join(favorite_dir, target_name)
    if os.path.exists(target) and not same_content(target):
        target_name = f"{stem}__{digest[:8]}{ext}"
        target = os.path.join(favorite_dir, target_name)
    if not os.path.exists(target):
        temp_path = f"{target}.{time.time_ns()}.part"
        try:
            shutil.copyfile(source, temp_path)
            os.replace(temp_path, target)
        finally:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
    return f"{marker}/favorite/{target_name}"


def _favorite_references(references):
    if not isinstance(references, dict):
        return {}
    result = {}
    for node_id, value in list(references.items())[:500]:
        node_id = str(node_id).strip()
        if not node_id:
            continue
        copied = _favorite_reference(value)
        if copied:
            result[node_id] = copied
    return result


@_endpoint
async def handle_presets(request):
    if request.method == "GET":
        key = str(request.query.get("key") or "").strip()
    else:
        body = await _json_body(request)
        key = str(body.get("key") or "").strip()
    if not presets_mod.valid_key(key):
        raise meta_mod.ApiError(400, "invalid_key", "工作流 key 不合法")
    if not presets_mod.key_in_use(key):
        raise meta_mod.ApiError(404, "key_not_found", "工作流 key 不存在")
    if request.method == "GET":
        return _ok(key=key, presets=presets_mod.load(key))
    name = presets_mod.clean_name(body.get("name"))
    if not name:
        raise meta_mod.ApiError(400, "invalid_preset_name", "预设名称不合法")
    try:
        saved = presets_mod.save(
            key,
            name,
            body.get("values") or {},
            overwrite=body.get("overwrite") is not False,
            visibility=body.get("visibility") or {},
            references=_favorite_references(body.get("references") or {}),
        )
    except FileExistsError:
        raise meta_mod.ApiError(409, "preset_exists", "预设名称已存在")
    except Exception as error:
        raise meta_mod.ApiError(500, "preset_save_failed", f"保存预设失败：{error}")
    _log("info", "保存参数预设", key=key, name=saved)
    return _ok(key=key, name=saved, presets=presets_mod.load(key))


@_endpoint
async def handle_presets_prune(request):
    removed = presets_mod.prune_orphans(7)
    if removed:
        _log("info", "清理孤立参数预设", count=len(removed))
    return _ok(removed=removed)


@_endpoint
async def handle_preset_delete(request):
    body = await _json_body(request)
    key = str(body.get("key") or "").strip()
    name = presets_mod.clean_name(body.get("name"))
    if not presets_mod.valid_key(key) or not name:
        raise meta_mod.ApiError(400, "invalid_preset", "预设参数不合法")
    if not presets_mod.key_in_use(key):
        raise meta_mod.ApiError(404, "key_not_found", "工作流 key 不存在")
    if not presets_mod.delete(key, name):
        raise meta_mod.ApiError(404, "preset_not_found", "预设不存在")
    _log("info", "删除参数预设", key=key, name=name)
    return _ok(key=key, presets=presets_mod.load(key))


@_endpoint
async def handle_input_images(request):
    """列出 reference/favorite 及旧平铺目录中的参考图，favorite 优先。"""
    client = str(request.query.get("client", "")).strip()
    if not CLIENT_SUFFIX_PATTERN.match(client):
        raise meta_mod.ApiError(400, "invalid_client", "client 标识不合法")
    root_dir = os.path.join(_input_directory(), "Ps-Comfy-TiHeaveN-V2")
    if not os.path.isdir(root_dir):
        return _ok(images=[])
    prefix = client + "_"
    by_name = {}

    def collect(folder, favorite):
        directory = os.path.join(root_dir, folder) if folder else root_dir
        if not os.path.isdir(directory):
            return
        for entry in os.scandir(directory):
            if not entry.is_file():
                continue
            name = entry.name
            if favorite:
                # 用户手动复制到 favorite 的图片不要求带客户端前缀。
                if not FAVORITE_IMAGE_PATTERN.fullmatch(name):
                    continue
                rest = name[len(prefix):] if name.startswith(prefix) else name
            else:
                if not name.startswith(prefix):
                    continue
                rest = name[len(prefix):]
                if not REFERENCE_IMAGE_PATTERN.fullmatch(rest):
                    continue
            try:
                mtime = entry.stat().st_mtime
            except OSError:
                continue
            rel = f"Ps-Comfy-TiHeaveN-V2/{folder}/{name}" if folder else f"Ps-Comfy-TiHeaveN-V2/{name}"
            by_name[name] = {
                "name": name,
                "displayName": rest,
                "path": rel,
                "favorite": bool(favorite),
                "mtime": mtime,
            }

    # 旧平铺目录先收集，reference 覆盖旧路径，favorite 最后覆盖，保证收藏优先。
    collect("", False)
    collect("reference", False)
    collect("favorite", True)
    images = list(by_name.values())
    images.sort(key=lambda item: (not item["favorite"], -item["mtime"]))
    return _ok(images=images)


def _node_defs_paths(locale):
    """本插件 nodeDefs 优先，DD-Translation 只补剩余参数。"""
    paths = []
    own = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locales", locale, "nodeDefs.json")
    if os.path.isfile(own):
        paths.append(own)
    try:
        import folder_paths

        roots = folder_paths.get_folder_paths("custom_nodes")
    except Exception:
        roots = []
    for root in roots:
        candidate = os.path.join(root, "ComfyUI-DD-Translation", "locales", locale, "nodeDefs.json")
        if os.path.isfile(candidate):
            paths.append(candidate)
            break
    return paths


@_endpoint
async def handle_param_translations(request):
    """返回 DD-Translation 中按参数 key 建立的中文名索引（不看节点名）。"""
    locale = request.query.get("locale", "zh")
    if locale not in ("zh", "zh-TW"):
        raise meta_mod.ApiError(400, "invalid_locale", "语言代码不合法")
    translations = {}
    for path in _node_defs_paths(locale):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            continue
        for node_def in data.values() if isinstance(data, dict) else []:
            inputs = node_def.get("inputs") if isinstance(node_def, dict) else None
            if not isinstance(inputs, dict):
                continue
            for key, descriptor in inputs.items():
                if not isinstance(descriptor, dict):
                    continue
                name = descriptor.get("name")
                if not isinstance(name, str):
                    continue
                name = name.strip()
                if not name or name == key or key in translations:
                    continue
                if not re.search(r"[\u4e00-\u9fff]", name):
                    continue
                translations[key] = name
    return _ok(locale=locale, translations=translations)


def _input_directory():
    import folder_paths

    getter = getattr(folder_paths, "get_input_directory", None)
    if getter is not None:
        try:
            path = getter()
            if path:
                return path
        except Exception:
            pass
    return os.path.join(folder_paths.base_path, "input")


SHARE_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


def _share_reference(value):
    """Resolve a preset reference without copying or creating anything."""
    marker = "Ps-Comfy-TiHeaveN-V2"
    raw = re.sub(r"\s*\[(?:input|output|temp)\]\s*$", "", str(value or ""), flags=re.IGNORECASE)
    raw = raw.replace("\\", "/").strip().lstrip("/")
    if raw.startswith(marker + "/"):
        rel = raw[len(marker) + 1:]
    elif raw.startswith(marker):
        rel = raw[len(marker):].lstrip("/")
    else:
        rel = raw
    parts = [part for part in rel.split("/") if part]
    if not parts or any(part in (".", "..") for part in parts):
        return None
    if parts[0] == "temp":
        return None
    if parts[0] not in ("reference", "favorite") and len(parts) != 1:
        return None
    if not parts[-1].lower().endswith(SHARE_IMAGE_EXTENSIONS):
        return None

    root = os.path.abspath(os.path.join(_input_directory(), marker))
    source = os.path.abspath(os.path.join(root, *parts))
    try:
        if os.path.commonpath([root, source]) != root or not os.path.isfile(source):
            return None
    except ValueError:
        return None
    relative = os.path.relpath(source, root).replace("\\", "/")
    return {
        "source": source,
        "relative": f"{marker}/{relative}",
        "name": os.path.basename(source),
        "size": os.path.getsize(source),
    }


def _share_preset_references(payload):
    raw_refs = payload.get("references") if isinstance(payload, dict) else None
    if not isinstance(raw_refs, dict):
        return []
    result = {}
    for value in raw_refs.values():
        resolved = _share_reference(value)
        if resolved:
            result[resolved["source"]] = resolved
    return list(result.values())


def _share_export_filename(base_name, preset_count):
    if not preset_count:
        suffix = ""
    elif preset_count == 1:
        suffix = "-1preset"
    else:
        suffix = f"-{preset_count}presets"
    return f"{base_name}{suffix}.psctpack"


def _share_export_context(category, name, selected_presets=None):
    category = paths.sanitize_category(category)
    name = paths.sanitize_name(name)
    files = _workflow_paths(category, name)
    if not os.path.isfile(files["ui"]) or not os.path.isfile(files["api"]):
        raise meta_mod.ApiError(
            409,
            "workflow_incomplete",
            "工作流缺少 UI JSON 或 .psapi，无法导出分享包",
        )

    try:
        meta, _prompt = meta_mod.read_psapi(files["api"])
    except Exception as error:
        raise meta_mod.ApiError(422, "invalid_psapi", f"读取 .psapi 失败：{error}")

    display_name = name
    key = str(meta.get("key") or "").strip()
    preset_file = None
    all_presets = {}
    if key and presets_mod.valid_key(key):
        try:
            candidate = presets_mod.preset_path(key)
        except ValueError:
            candidate = None
        if candidate and os.path.isfile(candidate):
            preset_file = candidate
            all_presets = presets_mod.load(key)

    if selected_presets is None:
        selected_names = sorted(all_presets)
    elif isinstance(selected_presets, list):
        selected_names = []
        for raw_name in selected_presets:
            preset_name = str(raw_name)
            if preset_name and preset_name not in selected_names:
                selected_names.append(preset_name)
        missing = [preset_name for preset_name in selected_names if preset_name not in all_presets]
        if missing:
            raise meta_mod.ApiError(400, "invalid_preset", "选择的预设不存在或已被删除")
    else:
        raise meta_mod.ApiError(400, "invalid_preset", "presets 必须是数组")

    selected_map = {preset_name: all_presets[preset_name] for preset_name in selected_names}
    preset_refs = {
        preset_name: _share_preset_references(payload)
        for preset_name, payload in all_presets.items()
    }

    references = {}
    for preset_name in selected_names:
        for info in preset_refs.get(preset_name, []):
            references[info["source"]] = info

    reference_list = []
    used_names = set()
    reference_by_source = {}
    for source, info in sorted(references.items(), key=lambda item: item[1]["relative"].lower()):
        target_name = info["name"]
        if target_name.lower() in used_names:
            stem, ext = os.path.splitext(target_name)
            digest = hashlib.sha256(source.encode("utf-8", errors="replace")).hexdigest()[:8]
            target_name = f"{stem}__{digest}{ext}"
        used_names.add(target_name.lower())
        item = {
            "name": info["name"],
            "relative": info["relative"],
            "archiveName": target_name,
            "source": info["source"],
            "size": info["size"],
            "thumb": f"{PREFIX}/thumb/{quote(info['relative'], safe='/')}",
        }
        reference_list.append(item)
        reference_by_source[source] = item

    preset_entries = []
    for preset_name in sorted(all_presets):
        entries = []
        for info in preset_refs.get(preset_name, []):
            item = reference_by_source.get(info["source"])
            if item:
                entries.append(
                    {
                        "name": item["name"],
                        "relative": item["relative"],
                        "archiveName": item["archiveName"],
                        "size": item["size"],
                        "thumb": item["thumb"],
                    }
                )
        preset_entries.append({"name": preset_name, "references": entries})

    workflow_archive = f"workflows/{paths.ROOT_NAME}/{category}/{name}.json"
    api_archive = f"workflows/{paths.ROOT_NAME}/{category}/{paths.API_PREFIX}{name}{paths.API_SUFFIX}"
    archive = {
        workflow_archive: files["ui"],
        api_archive: files["api"],
    }
    preset_bytes = None
    if preset_file and selected_names:
        preset_document = {
            "version": 1,
            "key": key,
            "presets": selected_map,
        }
        preset_bytes = (json.dumps(preset_document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        archive[f"presets/{key}.json"] = preset_bytes
    for item in reference_list:
        archive[f"favorite/{item['archiveName']}"] = item["source"]

    manifest = {
        "format": "psct-share",
        "formatVersion": 1,
        "appVersion": node_version(),
        "createdAt": paths.timestamp_iso(time.time()),
        "workflows": [
            {
                "category": category,
                "name": name,
                "displayName": display_name,
                "key": key,
            }
        ],
        "presets": [f"{key}.json"] if preset_bytes else [],
        "presetNames": selected_names,
        "assets": [item["archiveName"] for item in reference_list],
    }

    files_preview = [
        {
            "kind": "workflow",
            "name": f"{name}.json",
            "archive": workflow_archive,
            "size": os.path.getsize(files["ui"]),
        },
        {
            "kind": "psapi",
            "name": f"{paths.API_PREFIX}{name}{paths.API_SUFFIX}",
            "archive": api_archive,
            "size": os.path.getsize(files["api"]),
        },
    ]
    if preset_file:
        files_preview.append(
            {
                "kind": "preset",
                "name": f"{key}.json",
                "archive": f"presets/{key}.json",
                "size": os.path.getsize(preset_file),
                "presets": sorted(all_presets),
            }
        )

    base_name = re.sub(r"\.psctpack$", "", display_name, flags=re.IGNORECASE).strip() or name
    base_name = paths.sanitize_name(base_name, "PSCT分享包")
    return {
        "category": category,
        "name": name,
        "displayName": display_name,
        "key": key,
        "fileNameBase": base_name,
        "fileName": _share_export_filename(base_name, len(selected_names)),
        "presets": sorted(all_presets),
        "presetEntries": preset_entries,
        "selectedPresets": selected_names,
        "references": reference_list,
        "files": files_preview,
        "archive": archive,
        "manifest": manifest,
    }


@_endpoint
async def handle_share_export_preview(request):
    body = await _json_body(request)
    context = _share_export_context(body.get("category"), body.get("name"))
    return _ok(
        formatVersion=1,
        fileName=context["fileName"],
        fileNameBase=context["fileNameBase"],
        workflow={
            "category": context["category"],
            "name": context["name"],
            "displayName": context["displayName"],
            "key": context["key"],
        },
        counts={
            "workflows": 1,
            "presets": len(context["presets"]),
            "references": len(context["references"]),
        },
        presets=context["presets"],
        presetEntries=context["presetEntries"],
        files=context["files"],
        references=[
            {key: value for key, value in item.items() if key != "source"}
            for item in context["references"]
        ],
    )


@_endpoint
async def handle_share_export_download(request):
    body = await _json_body(request)
    selected_presets = body.get("presets")
    context = _share_export_context(body.get("category"), body.get("name"), selected_presets)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "manifest.json",
            json.dumps(context["manifest"], ensure_ascii=False, indent=2) + "\n",
        )
        for archive_name, source in context["archive"].items():
            if isinstance(source, (bytes, bytearray)):
                archive.writestr(archive_name, bytes(source))
            else:
                with open(source, "rb") as handle:
                    archive.writestr(archive_name, handle.read())
    payload = buffer.getvalue()
    _log(
        "info",
        "导出 PSCT 分享包",
        category=context["category"],
        name=context["name"],
        bytes=len(payload),
        references=len(context["references"]),
    )
    return web.Response(
        body=payload,
        content_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(context['fileName'])}",
            "Cache-Control": "no-store",
        },
    )


SHARE_IMPORT_MAX_BYTES = 100 * 1024 * 1024
SHARE_IMPORT_MAX_TOTAL = 300 * 1024 * 1024
SHARE_IMPORT_MAX_FILES = 200
SHARE_IMPORT_TTL = 1800
SHARE_IMPORT_TOKEN_RE = re.compile(r"^[a-f0-9]{32}$")
SHARE_IMPORT_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
SHARE_IMPORT_ALLOWED_EXTS = (".json", ".psapi") + SHARE_IMPORT_IMAGE_EXTS


def _share_import_root(create=False):
    root = os.path.join(
        paths.user_directory(), "default", presets_mod.DIR_NAME, "share-imports"
    )
    if create:
        os.makedirs(root, exist_ok=True)
    return root


def _share_import_cleanup():
    root = _share_import_root(create=False)
    if not os.path.isdir(root):
        return
    cutoff = time.time() - SHARE_IMPORT_TTL
    for entry in os.scandir(root):
        if not entry.is_dir():
            continue
        try:
            if entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry.path, ignore_errors=True)
        except OSError:
            continue


def _share_import_session(token):
    token = str(token or "")
    if not SHARE_IMPORT_TOKEN_RE.fullmatch(token):
        raise meta_mod.ApiError(400, "invalid_import_id", "导入会话无效")
    session = os.path.abspath(os.path.join(_share_import_root(create=False), token))
    root = os.path.abspath(_share_import_root(create=False))
    try:
        if os.path.commonpath([root, session]) != root or not os.path.isdir(session):
            raise meta_mod.ApiError(404, "import_not_found", "导入会话不存在或已过期")
    except ValueError:
        raise meta_mod.ApiError(404, "import_not_found", "导入会话不存在或已过期")
    return session


def _share_import_asset_name(value):
    marker = paths.ROOT_NAME
    raw = re.sub(r"\s*\[(?:input|output|temp)\]\s*$", "", str(value or ""), flags=re.IGNORECASE)
    raw = raw.replace("\\", "/").strip().lstrip("/")
    if raw.startswith(marker + "/"):
        raw = raw[len(marker) + 1:]
    elif raw.startswith(marker):
        raw = raw[len(marker):].lstrip("/")
    parts = [part for part in raw.split("/") if part]
    if not parts or any(part in (".", "..") for part in parts):
        return ""
    name = os.path.basename(parts[-1])
    if not name.lower().endswith(SHARE_IMPORT_IMAGE_EXTS):
        return ""
    return name


def _share_import_extract(package_path, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    total = 0
    try:
        archive = zipfile.ZipFile(package_path)
    except Exception as error:
        raise meta_mod.ApiError(400, "invalid_share_pack", f"不是有效的 ZIP 分享包：{error}")
    with archive:
        infos = archive.infolist()
        if not infos or len(infos) > SHARE_IMPORT_MAX_FILES:
            raise meta_mod.ApiError(400, "share_pack_too_many_files", "分享包文件数量超出限制")
        for info in infos:
            name = info.filename.replace("\\", "/")
            if not name or name.endswith("/"):
                continue
            if name.startswith("/") or any(part in ("", ".", "..") for part in name.split("/")):
                raise meta_mod.ApiError(400, "unsafe_share_path", "分享包包含不安全的路径")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise meta_mod.ApiError(400, "unsafe_share_path", "分享包不允许符号链接")
            suffix = os.path.splitext(name)[1].lower()
            if suffix not in SHARE_IMPORT_ALLOWED_EXTS:
                raise meta_mod.ApiError(400, "unsupported_share_file", f"分享包含不支持的文件：{name}")
            total += max(0, int(info.file_size))
            if total > SHARE_IMPORT_MAX_TOTAL:
                raise meta_mod.ApiError(413, "share_pack_too_large", "分享包解压后体积超出限制")
            target = os.path.abspath(os.path.join(target_dir, *name.split("/")))
            try:
                if os.path.commonpath([target_dir, target]) != target_dir:
                    raise meta_mod.ApiError(400, "unsafe_share_path", "分享包路径越界")
            except ValueError:
                raise meta_mod.ApiError(400, "unsafe_share_path", "分享包路径越界")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            written = 0
            with archive.open(info) as source, open(target + ".part", "wb") as handle:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > SHARE_IMPORT_MAX_TOTAL:
                        raise meta_mod.ApiError(413, "share_pack_too_large", "分享包解压后体积超出限制")
                    handle.write(chunk)
            os.replace(target + ".part", target)


def _share_import_thumbnail(path):
    try:
        payload = thumb.render_thumbnail(path)
        return "data:image/jpeg;base64," + base64.b64encode(payload).decode("ascii")
    except Exception:
        return ""


def _share_import_context(session_dir):
    extracted = os.path.join(session_dir, "extracted")
    manifest_path = os.path.join(extracted, "manifest.json")
    if not os.path.isfile(manifest_path):
        raise meta_mod.ApiError(400, "invalid_share_pack", "分享包缺少 manifest.json")
    try:
        with open(manifest_path, "r", encoding="utf-8") as handle:
            manifest = json.load(handle)
    except Exception as error:
        raise meta_mod.ApiError(400, "invalid_manifest", f"manifest.json 读取失败：{error}")
    if not isinstance(manifest, dict) or manifest.get("format") != "psct-share":
        raise meta_mod.ApiError(400, "invalid_manifest", "不是 PSCT 分享包")
    if int(manifest.get("formatVersion") or 0) != 1:
        raise meta_mod.ApiError(400, "unsupported_share_version", "不支持的分享包版本")
    workflows = manifest.get("workflows")
    if not isinstance(workflows, list) or len(workflows) != 1:
        raise meta_mod.ApiError(400, "invalid_share_workflow", "分享包必须只包含一个工作流")
    workflow = workflows[0] if isinstance(workflows[0], dict) else {}
    category = paths.sanitize_category(workflow.get("category"))
    name = paths.sanitize_name(workflow.get("name"))
    display_name = str(workflow.get("displayName") or name).strip() or name

    ui_path = os.path.join(extracted, "workflows", paths.ROOT_NAME, category, name + ".json")
    api_path = os.path.join(extracted, "workflows", paths.ROOT_NAME, category, paths.api_filename(name))
    if not os.path.isfile(ui_path) or not os.path.isfile(api_path):
        raise meta_mod.ApiError(400, "share_workflow_missing", "分享包缺少工作流 JSON 或 .psapi")

    try:
        psapi, _prompt = meta_mod.read_psapi(api_path)
    except Exception as error:
        raise meta_mod.ApiError(400, "invalid_psapi", f"分享包中的 .psapi 无效：{error}")
    key = str(psapi.get("key") or workflow.get("key") or "").strip()
    preset_file = os.path.join(extracted, "presets", key + ".json") if key else ""
    presets_raw = {}
    if preset_file and os.path.isfile(preset_file):
        try:
            with open(preset_file, "r", encoding="utf-8") as handle:
                preset_doc = json.load(handle)
            raw = preset_doc.get("presets") if isinstance(preset_doc, dict) else None
            if isinstance(raw, dict):
                presets_raw = {str(name): payload for name, payload in raw.items() if isinstance(payload, dict)}
        except Exception as error:
            raise meta_mod.ApiError(400, "invalid_preset", f"分享包中的预设无效：{error}")

    favorite_dir = os.path.join(extracted, "favorite")
    preset_entries = []
    for preset_name in sorted(presets_raw):
        payload = presets_raw[preset_name]
        raw_refs = payload.get("references") if isinstance(payload, dict) else None
        entries = []
        if isinstance(raw_refs, dict):
            for value in raw_refs.values():
                asset_name = _share_import_asset_name(value)
                if not asset_name:
                    raw_name = os.path.basename(str(value or "").replace("\\", "/")) or str(value or "")
                    entries.append(
                        {
                            "name": raw_name,
                            "exists": False,
                            "size": 0,
                            "thumb": "",
                        }
                    )
                    continue
                source = os.path.join(favorite_dir, asset_name)
                exists = os.path.isfile(source)
                entries.append(
                    {
                        "name": asset_name,
                        "exists": exists,
                        "size": os.path.getsize(source) if exists else 0,
                        "thumb": _share_import_thumbnail(source) if exists else "",
                    }
                )
        preset_entries.append({"name": preset_name, "references": entries})

    return {
        "manifest": manifest,
        "category": category,
        "name": name,
        "displayName": display_name,
        "key": key,
        "ui_path": ui_path,
        "api_path": api_path,
        "preset_path": preset_file if preset_file and os.path.isfile(preset_file) else "",
        "presets": presets_raw,
        "presetEntries": preset_entries,
        "favorite_dir": favorite_dir,
    }


def _share_import_existing_names(category):
    directory = paths.safe_path(category)
    result = set()
    try:
        entries = os.scandir(directory)
    except OSError:
        return result
    for entry in entries:
        if entry.is_file():
            name = paths.parse_workflow_name(entry.name)["name"]
            result.add(unicodedata.normalize("NFC", name).casefold())
    return result


def _share_import_validate_name(name, category):
    raw = str(name or "")
    if not raw or raw != raw.strip():
        raise meta_mod.ApiError(400, "invalid_name", "工作流名称不能为空，且不能以空格开头或结尾")
    if len(raw) > paths.MAX_NAME_LEN:
        raise meta_mod.ApiError(400, "invalid_name", f"工作流名称不能超过 {paths.MAX_NAME_LEN} 个字符")
    if re.search(r'[\\/:*?"<>|\x00-\x1f\x7f]', raw):
        raise meta_mod.ApiError(400, "invalid_name", '工作流名称不能包含 \\ / : * ? " < > |')
    if raw.startswith(".") or raw.endswith("."):
        raise meta_mod.ApiError(400, "invalid_name", "工作流名称不能以点开头或结尾")
    if raw.upper() in paths._WIN_RESERVED:
        raise meta_mod.ApiError(400, "invalid_name", "工作流名称不能使用系统保留名")
    normalized = unicodedata.normalize("NFC", raw).casefold()
    if normalized in _share_import_existing_names(category):
        raise meta_mod.ApiError(409, "workflow_exists", "工作流名称已存在，请修改名称")
    target = _workflow_paths(category, raw)
    if os.path.exists(target["ui"]) or os.path.exists(target["api"]):
        raise meta_mod.ApiError(409, "workflow_exists", "工作流名称已存在，请修改名称")
    return raw


def _share_import_copy_reference(source, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    original = os.path.basename(source)
    stem, ext = os.path.splitext(original)
    ext = ext.lower() if ext.lower() in SHARE_IMPORT_IMAGE_EXTS else ".png"
    stem = paths.sanitize_name(stem, "image")
    target_name = stem + ext
    target = os.path.join(target_dir, target_name)
    if os.path.exists(target):
        try:
            if os.path.getsize(source) == os.path.getsize(target):
                with open(source, "rb") as left, open(target, "rb") as right:
                    if hashlib.sha256(left.read()).digest() == hashlib.sha256(right.read()).digest():
                        return target_name, target, False
        except OSError:
            pass
        digest = hashlib.sha256(source.encode("utf-8", errors="replace")).hexdigest()[:8]
        target_name = f"{stem}__{digest}{ext}"
        target = os.path.join(target_dir, target_name)
        counter = 2
        while os.path.exists(target):
            target_name = f"{stem}__{digest}_{counter}{ext}"
            target = os.path.join(target_dir, target_name)
            counter += 1
    temp = target + ".part"
    with open(source, "rb") as handle, open(temp, "wb") as out:
        shutil.copyfileobj(handle, out)
    os.replace(temp, target)
    return target_name, target, True


def _share_import_missing(selected, preset_entries):
    missing = []
    entries = {entry["name"]: entry for entry in preset_entries}
    for preset_name in selected:
        for reference in entries.get(preset_name, {}).get("references", []):
            if not reference.get("exists"):
                missing.append({"preset": preset_name, "file": reference.get("name") or ""})
    return missing


@_endpoint
async def handle_share_import_preview(request):
    _share_import_cleanup()
    token = secrets.token_hex(16)
    session_dir = os.path.join(_share_import_root(create=True), token)
    os.makedirs(session_dir, exist_ok=False)
    package_path = os.path.join(session_dir, "package.psctpack")
    try:
        reader = await request.multipart()
        field = await reader.next()
        while field is not None and field.name != "file":
            await field.release()
            field = await reader.next()
        if field is None or not field.filename:
            raise meta_mod.ApiError(400, "missing_file", "请选择 .psctpack 文件")
        if not str(field.filename).lower().endswith(".psctpack"):
            raise meta_mod.ApiError(400, "invalid_extension", "只支持 .psctpack 文件")
        total = 0
        with open(package_path, "wb") as handle:
            while True:
                chunk = await field.read_chunk(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > SHARE_IMPORT_MAX_BYTES:
                    raise meta_mod.ApiError(413, "share_pack_too_large", "分享包超过大小限制")
                handle.write(chunk)
        if total <= 0:
            raise meta_mod.ApiError(400, "empty_share_pack", "分享包为空")
        _share_import_extract(package_path, os.path.join(session_dir, "extracted"))
        context = _share_import_context(session_dir)
    except Exception:
        shutil.rmtree(session_dir, ignore_errors=True)
        raise

    references = [ref for entry in context["presetEntries"] for ref in entry["references"]]
    return _ok(
        importId=token,
        sourceName=os.path.basename(str(field.filename)),
        workflowName=context["displayName"],
        category=context["category"],
        key=context["key"],
        counts={
            "workflows": 1,
            "presets": len(context["presetEntries"]),
            "references": len(references),
        },
        presets=[entry["name"] for entry in context["presetEntries"]],
        presetEntries=context["presetEntries"],
    )


@_endpoint
async def handle_share_import_apply(request):
    body = await _json_body(request)
    session_dir = _share_import_session(body.get("importId"))
    context = _share_import_context(session_dir)
    category = paths.sanitize_category(body.get("category") or context["category"])
    if category not in paths.list_categories():
        raise meta_mod.ApiError(400, "invalid_category", "目标分组不存在")
    name = _share_import_validate_name(body.get("name"), category)

    selected = body.get("presets")
    if selected is None:
        selected = [entry["name"] for entry in context["presetEntries"]]
    if not isinstance(selected, list):
        raise meta_mod.ApiError(400, "invalid_preset", "presets 必须是数组")
    selected = list(dict.fromkeys(str(item) for item in selected))
    available = {entry["name"] for entry in context["presetEntries"]}
    if any(item not in available for item in selected):
        raise meta_mod.ApiError(400, "invalid_preset", "选择的预设不属于该分享包")
    missing = _share_import_missing(selected, context["presetEntries"])
    if missing:
        raise meta_mod.ApiError(
            422,
            "missing_reference",
            "所选预设缺少参考图，无法导入",
            {"missing": missing},
        )

    target = _workflow_paths(category, name)
    if os.path.exists(target["ui"]) or os.path.exists(target["api"]):
        raise meta_mod.ApiError(409, "workflow_exists", "工作流名称已存在，请修改名称")

    old_key = context["key"]
    new_key = old_key
    if not presets_mod.valid_key(old_key) or presets_mod.key_in_use(old_key):
        new_key = presets_mod.ensure_key("", exclude=target["api"])
    if presets_mod.valid_key(new_key) and os.path.exists(presets_mod.preset_path(new_key)):
        new_key = presets_mod.ensure_key("", exclude=target["api"])

    copied_refs = []
    try:
        with open(context["ui_path"], "r", encoding="utf-8") as handle:
            ui_document = json.load(handle)
        with open(context["api_path"], "r", encoding="utf-8") as handle:
            psapi_document = json.load(handle)
        preset_document = None
        if selected and context["preset_path"]:
            with open(context["preset_path"], "r", encoding="utf-8") as handle:
                source_preset = json.load(handle)
            source_presets = source_preset.get("presets") if isinstance(source_preset, dict) else {}
            if not isinstance(source_presets, dict):
                raise ValueError("preset document has no presets")
            selected_presets = {}
            target_favorite = os.path.join(_input_directory(), paths.ROOT_NAME, "favorite")
            for preset_name in selected:
                payload = source_presets.get(preset_name)
                if not isinstance(payload, dict):
                    raise ValueError(f"preset missing: {preset_name}")
                copied = json.loads(json.dumps(payload, ensure_ascii=False))
                refs = copied.get("references")
                if isinstance(refs, dict):
                    for node_id, value in list(refs.items()):
                        asset_name = _share_import_asset_name(value)
                        source = os.path.join(context["favorite_dir"], asset_name) if asset_name else ""
                        if not asset_name or not os.path.isfile(source):
                            raise ValueError(f"reference missing: {asset_name or value}")
                        new_name, copied_target, created_ref = _share_import_copy_reference(source, target_favorite)
                        if created_ref:
                            copied_refs.append(copied_target)
                        refs[node_id] = f"{paths.ROOT_NAME}/favorite/{new_name}"
                selected_presets[preset_name] = copied
            preset_document = {
                "version": 1,
                "key": new_key,
                "presets": selected_presets,
            }
    except Exception as error:
        for path in copied_refs:
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
        raise meta_mod.ApiError(422, "import_prepare_failed", f"准备导入失败：{error}")

    meta = psapi_document.setdefault("meta", {})
    meta["key"] = new_key
    workflow_meta = meta.setdefault("workflow", {})
    workflow_meta.pop("displayName", None)
    source_meta = meta.setdefault("source", {})
    source_meta["uiFile"] = name + ".json"
    source_meta["uiMtime"] = time.time()

    created = []
    try:
        paths.atomic_write_json(target["ui"], ui_document, make_backup=False)
        created.append(target["ui"])
        paths.atomic_write_json(target["api"], psapi_document, make_backup=False)
        created.append(target["api"])
        if preset_document:
            presets_mod.preset_directory(create=True)
            preset_target = presets_mod.preset_path(new_key)
            paths.atomic_write_json(preset_target, preset_document, make_backup=False)
            created.append(preset_target)
    except Exception:
        for path in created + copied_refs:
            try:
                if os.path.isfile(path):
                    os.remove(path)
            except OSError:
                pass
        raise

    shutil.rmtree(session_dir, ignore_errors=True)
    _log("info", "导入 PSCT 分享包", category=category, name=name, key=new_key, presets=len(selected))
    notify_tree_changed("import_share")
    return _ok(
        category=category,
        name=name,
        key=new_key,
        presets=selected,
        renamedKey=new_key != old_key,
    )


@_endpoint
async def handle_share_import_cancel(request):
    body = await _json_body(request)
    session_dir = _share_import_session(body.get("importId"))
    shutil.rmtree(session_dir, ignore_errors=True)
    return _ok(cancelled=True)


_UPLOAD_SESSIONS = {}
UPLOAD_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,80}$")
UPLOAD_CHUNK_MAX = 8 * 1024 * 1024
UPLOAD_TOTAL_MAX = 10000
UPLOAD_SESSION_TTL = 3600


def _upload_temp_dir():
    import folder_paths

    getter = getattr(folder_paths, "get_temp_directory", None)
    if getter is not None:
        try:
            path = getter()
            if path:
                os.makedirs(path, exist_ok=True)
                return path
        except Exception:
            pass
    path = os.path.join(folder_paths.base_path, "temp")
    os.makedirs(path, exist_ok=True)
    return path


def _cleanup_upload_sessions():
    now = time.time()
    for upload_id, session in list(_UPLOAD_SESSIONS.items()):
        if now - session.get("created", now) <= UPLOAD_SESSION_TTL:
            continue
        _UPLOAD_SESSIONS.pop(upload_id, None)
        try:
            if os.path.isfile(session["path"]):
                os.remove(session["path"])
        except OSError:
            pass


def _upload_filename(raw_name):
    raw = os.path.basename(str(raw_name or "upload.png"))
    stem, ext = os.path.splitext(raw)
    ext = ext.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        ext = ".png"
    return paths.sanitize_name(stem, "upload") + ext


@_endpoint
async def handle_upload_chunk(request):
    _cleanup_upload_sessions()
    upload_id = str(request.query.get("uploadId") or "")
    filename = _upload_filename(request.query.get("filename"))
    scope = str(request.query.get("scope") or "reference").strip().lower()
    if scope not in ("temp", "reference"):
        raise meta_mod.ApiError(400, "invalid_scope", "上传目录只允许 temp 或 reference")
    if not UPLOAD_ID_PATTERN.match(upload_id):
        raise meta_mod.ApiError(400, "invalid_upload_id", "uploadId 无效")
    try:
        index = int(request.query.get("index", "-1"))
        total = int(request.query.get("total", "0"))
    except (TypeError, ValueError):
        raise meta_mod.ApiError(400, "invalid_chunk", "分块编号无效")
    if total < 1 or total > UPLOAD_TOTAL_MAX or index < 0 or index >= total:
        raise meta_mod.ApiError(400, "invalid_chunk", "分块编号超出范围")

    chunk = await request.read()
    if not chunk:
        raise meta_mod.ApiError(400, "empty_chunk", "分块内容为空")
    if len(chunk) > UPLOAD_CHUNK_MAX:
        raise meta_mod.ApiError(413, "chunk_too_large", "单个分块过大")

    session = _UPLOAD_SESSIONS.get(upload_id)
    if index == 0:
        if session:
            try:
                if os.path.isfile(session["path"]):
                    os.remove(session["path"])
            except OSError:
                pass
        temp_path = os.path.join(_upload_temp_dir(), f"psct-upload-{upload_id}.part")
        with open(temp_path, "wb"):
            pass
        session = {
            "path": temp_path,
            "name": filename,
            "scope": scope,
            "total": total,
            "next": 0,
            "bytes": 0,
            "created": time.time(),
        }
        _UPLOAD_SESSIONS[upload_id] = session
    elif not session:
        raise meta_mod.ApiError(410, "upload_missing", "分块会话不存在，请重新上传")
    elif session["total"] != total or session["name"] != filename or session.get("scope") != scope:
        raise meta_mod.ApiError(409, "upload_conflict", "分块参数不一致")

    if index != session["next"]:
        raise meta_mod.ApiError(409, "chunk_out_of_order", f"期望第 {session['next']} 块")

    try:
        with open(session["path"], "ab") as handle:
            handle.write(chunk)
        session["next"] = index + 1
        session["bytes"] += len(chunk)
    except OSError as error:
        _UPLOAD_SESSIONS.pop(upload_id, None)
        raise meta_mod.ApiError(500, "write_failed", f"写入分块失败：{error}")

    if index + 1 < total:
        return _ok(received=session["bytes"], complete=False, chunk=index, total=total)

    root_dir = os.path.join(_input_directory(), "Ps-Comfy-TiHeaveN-V2")
    target_dir = os.path.join(root_dir, scope)
    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.abspath(os.path.join(target_dir, filename))
    if os.path.commonpath([target_dir, target_path]) != target_dir:
        raise meta_mod.ApiError(403, "forbidden_path", "目标路径越界")
    try:
        os.replace(session["path"], target_path)
    except OSError as error:
        raise meta_mod.ApiError(500, "finalize_failed", f"完成上传失败：{error}")
    _UPLOAD_SESSIONS.pop(upload_id, None)
    _log("info", "分块上传完成", name=filename, scope=scope, chunks=total, bytes=session["bytes"])
    subfolder = f"Ps-Comfy-TiHeaveN-V2/{scope}"
    return _ok(
        name=filename,
        subfolder=subfolder,
        path=f"{subfolder}/{filename}",
        favorite=False,
        complete=True,
        bytes=session["bytes"],
    )


@_endpoint
async def handle_thumb(request):
    relative = request.match_info.get("path", "")
    if not relative:
        raise meta_mod.ApiError(400, "missing_path", "缺少图片路径")
    # 兼容 ComfyUI 新前端的资产标记：clipspace/x.png [input]
    relative = re.sub(r"\s*\[(?:input|output|temp)\]\s*$", "", relative, flags=re.IGNORECASE)
    root = _input_directory()
    file_path = os.path.abspath(os.path.join(root, relative))
    if os.path.commonpath([root, file_path]) != root:
        raise meta_mod.ApiError(403, "forbidden_path", "路径越界")
    if not os.path.isfile(file_path):
        raise meta_mod.ApiError(404, "image_not_found", f"图片不存在：{relative}")
    payload = thumb.render_thumbnail(file_path)
    return web.Response(body=payload, content_type="image/jpeg")


ROUTES = (
    ("GET", f"{PREFIX}/info", handle_info),
    ("GET", f"{PREFIX}/tree", handle_tree),
    ("POST", f"{PREFIX}/mkdir", handle_mkdir),
    ("POST", f"{PREFIX}/rmdir", handle_rmdir),
    ("POST", f"{PREFIX}/export", handle_export),
    ("POST", f"{PREFIX}/share/export/preview", handle_share_export_preview),
    ("POST", f"{PREFIX}/share/export/download", handle_share_export_download),
    ("POST", f"{PREFIX}/share/import/preview", handle_share_import_preview),
    ("POST", f"{PREFIX}/share/import/apply", handle_share_import_apply),
    ("POST", f"{PREFIX}/share/import/cancel", handle_share_import_cancel),
    ("POST", f"{PREFIX}/move", handle_move),
    ("POST", f"{PREFIX}/copy", handle_copy),
    ("POST", f"{PREFIX}/upload/chunk", handle_upload_chunk),
    ("DELETE", f"{PREFIX}/file", handle_delete),
    ("GET", f"{PREFIX}/locales/{{file}}", handle_locales),
    ("GET", f"{PREFIX}/prompt-history", handle_prompt_history),
    ("POST", f"{PREFIX}/prompt-history", handle_prompt_history),
    ("POST", f"{PREFIX}/keys/dedupe", handle_keys_dedupe),
    ("GET", f"{PREFIX}/presets", handle_presets),
    ("POST", f"{PREFIX}/presets", handle_presets),
    ("POST", f"{PREFIX}/presets/delete", handle_preset_delete),
    ("POST", f"{PREFIX}/presets/prune", handle_presets_prune),
    ("GET", f"{PREFIX}/input-images", handle_input_images),
    ("GET", f"{PREFIX}/param-translations", handle_param_translations),
    ("GET", f"{PREFIX}/thumb/{{path:.*}}", handle_thumb),
    ("POST", f"{PREFIX}/order", handle_order),
    ("GET", f"{PREFIX}/plugin", handle_plugin_status),
    ("POST", f"{PREFIX}/plugin", handle_plugin_report),
    ("GET", f"{PREFIX}/meta", handle_meta_read),
    ("POST", f"{PREFIX}/meta/param-order", handle_meta_param_order),
    ("POST", f"{PREFIX}/log", handle_log_append),
    ("GET", f"{PREFIX}/log", handle_log_tail),
    ("GET", f"{PREFIX}/logs", handle_logs_list),
    ("GET", f"{PREFIX}/logs/file", handle_logs_read),
    ("POST", f"{PREFIX}/logs/delete", handle_logs_delete),
    ("POST", f"{PREFIX}/logs/clear", handle_logs_clear),
)


GUARD_KEY = "ps_comfy_tiheaven_v2_routes"


def register_routes(app):
    """把路由挂到 aiohttp 应用上；重复注册只告警（junction + 复制双份安装时会发生）。"""
    try:
        if app.get(GUARD_KEY):
            _logger().warning("[PSCT] 路由已注册过，跳过重复注册")
            return 0
        app[GUARD_KEY] = True
    except Exception:
        # Application 不支持映射接口时退回逐个 try/except
        pass

    registered = 0
    for method, path, handler in ROUTES:
        try:
            app.router.add_route(method, path, handler)
            registered += 1
        except Exception as error:
            _logger().warning("[PSCT] 路由 %s %s 注册失败（可能已存在）：%s", method, path, error)
    return registered
