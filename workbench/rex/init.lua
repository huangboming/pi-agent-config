rex.bind("ctrl+a>ctrl+a", "pane.send_key", { key = "ctrl+a" })
rex.bind("ctrl+a>r", "client.config.reload")
rex.bind("ctrl+a>d", "client.host.disconnect")
rex.bind("ctrl+a>c", "client.host.connect")
rex.bind("ctrl+a>shift+\\", "pane.split", { direction = "right" })
rex.bind("ctrl+a>-", "pane.split", { direction = "down" })

rex.bind("delete", "pane.send_key", { key = "ctrl+d" })

rex.unbind("shift+cmd+p")
rex.bind("cmd+p", "client.palette.toggle")

rex.bind("shift+cmd+]", "session.next")
rex.bind("shift+cmd+[", "session.previous")
