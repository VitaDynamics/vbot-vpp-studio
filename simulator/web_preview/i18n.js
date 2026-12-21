'use strict';

// Only bind the original UI. Project names, logs and app output are never translated.
const t = (() => {
  const zh = {
    // Common
    "Language": "语言",
    "Preview": "应用预览",
    "Pause scrolling": "暂停滚动",
    "Resume scrolling": "继续滚动",
    // Workspace
    "VPP Studio · Workspace": "VPP Studio · 应用工作区",
    "Workspace": "本地工作区",
    "Diagnostics": "环境诊断",
    "Open builds": "打开产物目录",
    "Guide ↗": "开发指南 ↗",
    "Projects": "应用工程",
    "Find a project by name or ID": "查找工程名称或 ID",
    "Find a project": "查找工程",
    "Open projects": "打开工程目录",
    "Refresh": "刷新列表",
    "＋ New app": "＋ 创建应用",
    "Activity": "操作记录",
    "Full output": "详细输出",
    "Projects are saved in apps and packages in dist. Simulations and tests run code on your computer. Only open projects you trust.": "工程保存在 apps，安装包保存在 dist。仿真和测试会在本机执行代码，请仅打开可信工程。",
    "New app": "创建应用",
    "App ID": "应用 ID",
    "Start with a lowercase letter. Use lowercase letters, digits, hyphens or underscores.": "小写字母开头，可包含数字、短横线或下划线",
    "Components": "应用组件",
    "Select one or both": "可单选或同时选择",
    "Conversation skills": "对话技能",
    "Describe how the robot should respond to a request.": "用自然语言描述大头听到指令后该如何回应。",
    "On-robot code": "设备程序",
    "Run Python on the robot to read sensors or control hardware.": "在大头上运行 Python，读取传感器或控制硬件。",
    "Let the agent call the device program": "允许 Agent 调用设备程序",
    "Include a local network status page": "附带局域网状态页",
    "Project preview": "工程预览",
    "Cancel": "取消",
    "Create project": "创建工程",
    "Check": "静态检查",
    "Build and validate": "打包校验",
    "Simulate": "启动仿真",
    "Restart": "重启仿真",
    "Run tests": "运行测试",
    "Show package": "定位安装包",
    "Stop": "停止仿真",
    "Open folder": "打开目录",
    "Session expired. Refresh the page.": "会话已过期，请刷新页面",
    "Select at least one component.": "请至少选择一个组件。",
    "Edit SKILL.md, then build the package.": "编辑 SKILL.md 后可直接打包。",
    "A read-only tool lets the agent check the app version.": "已包含只读工具，Agent 可通过它查询应用版本。",
    "You can simulate the device program in the debugger.": "可在调试台仿真设备程序。",
    "View the battery level over the local network after installation.": "安装后可在局域网内查看电量。",
    "Copied": "已复制",
    "Copy failed": "复制失败",
    "Project details": "工程详情",
    "Project folder": "工程目录",
    "Last build": "上次打包",
    "Copy path": "复制路径",
    "Copy SHA-256": "复制 SHA-256",
    "Copy results": "复制结果",
    "Simulation log": "仿真日志",
    "Loading…": "正在读取…",
    "Simulation output": "仿真进程输出",
    "Copy log": "复制日志",
    "Waiting for app output…": "等待应用输出…",
    "No output for this run": "本次运行没有应用输出",
    "Could not read the log": "日志读取失败",
    "Project": "工程名称",
    "Status": "状态",
    "Actions": "操作",
    "Show or hide project details": "展开或收起工程详情",
    "Invalid configuration": "配置错误",
    "Not started": "未启动",
    "Hardware required": "需硬件",
    "Agent only": "仅对话",
    "Running": "仿真中",
    "Stopped": "已停止",
    "Exited": "已退出",
    "Start failed": "启动失败",
    "Debugger": "调试台",
    "No matching projects": "没有匹配的工程",
    "Build and validation passed": "打包和校验通过",
    "Files": "文件",
    "Warnings": "提示",
    "Tests passed": "测试通过",
    "No tests folder": "未提供 tests 目录",
    "Simulation started. Open the debugger to inspect it.": "仿真已启动，可打开调试台",
    "Project reloaded. The debugger URL is unchanged.": "已重新加载工程，调试台地址保持不变",
    "Simulation stopped": "仿真已停止",
    "Failed": "失败",
    "Done": "完成",
    "View details": "请查看详情",
    "Details": "详情",
    "Tests failed": "测试失败",
    "No tests found": "未发现测试用例",
    "Tests complete": "测试完成",
    "Action failed": "操作失败",
    "Enter a valid app ID.": "请输入有效的应用 ID",
    "Linked project folders are not supported.": "工作区不支持链接目录",
    "Missing app components.": "缺少应用组件",
    "Check the app folder and manifest.json.": "请检查应用目录和 manifest.json",
    "The simulation has stopped. Start it again.": "仿真已停止，请重新启动",
    "The simulation is running. Refresh the list.": "仿真已启动，请刷新列表",
    "Build and validate the app first.": "请先打包校验",
    "The package was moved or deleted. Build it again.": "安装包已移动或删除，请重新打包",
    "Select the app components.": "请选择应用组件",
    "The app is missing manifest.json.": "应用缺少 manifest.json",
    "Unknown action.": "未知操作",
    // Simulator
    "Simulator · VBOT VPP Studio": "仿真调试台 · VBOT VPP Studio",
    "Simulator": "仿真调试台",
    "Connecting": "连接中",
    "Export report": "导出报告",
    "Download a summary without speech transcripts or event parameters": "导出统计摘要，不含语音原文和事件参数",
    "Debugger panels": "调试面板",
    "Inputs": "模拟输入",
    "Outputs": "设备输出",
    "Events": "事件记录",
    "Screen": "设备屏幕",
    "Preview an image in this browser only": "仅在此浏览器试放图片",
    "Try image": "试放图片",
    "Full screen": "放大屏幕",
    "Simulated display": "虚拟屏幕画面",
    "Waiting for an image": "等待画面",
    "Screen covered": "屏幕已遮挡",
    "Local image preview": "本地试放画面",
    "Idle": "待机",
    "Fit image": "完整显示",
    "Center crop": "居中裁剪",
    "Back to simulation": "返回仿真",
    "Hardware": "硬件反馈",
    "Ear lights": "耳灯",
    "Off": "关闭",
    "On": "开启",
    "Action": "动作",
    "Expression": "表情",
    "Head": "头部",
    "Speech output": "语音输出",
    "No speech yet": "暂无语音",
    "Spatial view": "空间视图",
    "Obstacles": "障碍物地图",
    "Path": "运动轨迹",
    "Zoom out": "缩小",
    "Fit view": "适应视图",
    "Zoom in": "放大",
    "Quadruped and 3D obstacles. Use the arrow keys to rotate, plus and minus to zoom, and Home to reset.": "大头四足机器狗与三维障碍物地图，方向键旋转，加减键缩放，Home 重置",
    "Obstacle height": "障碍物高度",
    "Drag to rotate · Right-drag to pan · Scroll to zoom": "拖动旋转 · 右键平移 · 滚轮缩放",
    "Top view": "俯视",
    "Reset view": "重置视图",
    "Yaw": "航向",
    "Filter events": "筛选事件",
    "All events": "全部事件",
    "Manual input": "手动输入",
    "Runtime": "运行状态",
    "Scenarios": "场景回放",
    "Clear visible events": "清空当前列表",
    "Recent events": "最近事件",
    "Local only": "仅本地",
    "Posture": "姿态",
    "Stand": "站立",
    "Lie down": "趴下",
    "Battery": "电池电量",
    "Obstacle X": "障碍物位置 X",
    "Center depth": "中心深度",
    "Interactions": "交互事件",
    "Head tap": "摸头",
    "Remote": "遥控按键",
    "Wake word": "语音唤醒",
    "Wake word · 45°": "小维 · 45°",
    "Body pose": "人体姿态",
    "Recognized speech": "语音识别文本",
    "Enter recognized speech": "输入语音识别文本",
    "Send recognized speech": "发送识别文本",
    "Fault injection": "故障注入",
    "Cover screen": "遮挡屏幕",
    "Missing depth calibration": "缺失深度标定",
    "Interrupt": "打断输入",
    "Cut audio": "抢占音频",
    "Take over": "接管遥控",
    "Connected": "仿真已连接",
    "Disconnected. Retrying…": "连接已断开，重试中",
    "Input failed": "输入未生效",
    "Full screen is unavailable in this browser.": "浏览器不支持全屏显示",
    "App": "应用",
    "Scenario": "场景",
    "Display": "屏幕",
    "Teleop": "遥控",
    "Speech": "语音",
    "No matching events": "没有匹配的事件",
    "Waiting for events": "等待新事件",
    "Local preview": "本地试放",
    "Covered": "已遮挡",
    "Active": "显示中",
    "System expression": "系统表情",
    "Original": "原图",
    "Use a PNG, JPEG or GIF up to 32 MiB.": "请使用不超过 32 MiB 的 PNG、JPEG 或 GIF。",
    "Could not decode the image. Check the file.": "图片解码失败，请检查文件。",
    "Uncalibrated": "未标定",
    "Drag to pan · Scroll to zoom": "拖动平移 · 滚轮缩放",
    "Could not load the map": "地图读取失败",
    "Could not load the model": "模型加载失败",
    "Screen cover": "屏幕遮挡",
    "Depth calibration": "深度标定",
    "Restored": "已恢复",
    "Missing": "缺失",
    "Obstacle position": "障碍物位置",
    "Run": "会话",
    "ready": "就绪",
    "unavailable": "不可用",
    "starting": "启动中",
  };
  const picker = document.getElementById('language');
  const translate = (key) => picker.value === 'zh-CN' && Object.hasOwn(zh, key) ? zh[key] : key;
  const bindings = [];
  const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const original = node.nodeValue;
    const key = original.trim();
    if (Object.hasOwn(zh, key)) bindings.push(() => (node.nodeValue = original.replace(key, translate(key))));
  }
  for (const node of document.querySelectorAll('[title], [placeholder], [aria-label], [alt]')) {
    for (const attr of ['title', 'placeholder', 'aria-label', 'alt']) {
      const key = node.getAttribute(attr);
      if (key && Object.hasOwn(zh, key)) bindings.push(() => node.setAttribute(attr, translate(key)));
    }
  }

  // The workspace and debugger use different random ports. A host-only preference
  // follows both, even after a restart. Never infer the language from the OS.
  function apply(lang) {
    picker.value = lang;
    document.documentElement.lang = lang;
    for (const update of bindings) update();
    document.dispatchEvent(new Event('vpp-language-change'));
  }
  function restore() {
    if (!navigator.cookieEnabled) return;
    try {
      const lang = document.cookie.split('; ').includes('vpp_ui_language=zh-CN') ? 'zh-CN' : 'en';
      if (lang !== document.documentElement.lang || lang !== picker.value) apply(lang);
    } catch {
      // The selector still works when the browser blocks cookies.
    }
  }
  picker.onchange = () => {
    apply(picker.value);
    try {
      document.cookie = 'vpp_ui_language=' + picker.value + '; Max-Age=31536000; Path=/; SameSite=Strict';
    } catch {
      // Keep the in-memory choice for this page.
    }
  };
  restore();
  window.addEventListener('focus', restore);
  return translate;
})();
