param([string]$Key)

switch ($Key) {
    'missing_env' {
        Write-Host "  [缺失] 未找到 SpireAdvisor 的 Python 环境（venv 或 Windows 便携版 py311）。"
        Write-Host "         请先安装 SpireAdvisor，并启动游戏一次，等它完成运行环境初始化后再运行本工具。"
        Write-Host "         下载地址：https://github.com/YuuLuo/spire-advisor"
    }
    'weight_failed' {
        Write-Host "  [缺失] 权重下载失败。请手动从 https://github.com/YuuLuo/spirenet/releases 下载 .pt 放入模型目录。"
    }
    'ready' {
        Write-Host "  准备就绪。双击 review.bat（或 scripts\review.bat）开始复盘。"
    }
}
