from db import init,setup_admin
from getpass import getpass
if __name__ == "__main__":
    init()
    try:
        name=input("Nome do administrador: ")
        email=input("E-mail: ")
        password=getpass("Senha (mínimo 10 caracteres): ")
        if password!=getpass("Confirme a senha: "): raise ValueError("Senhas diferentes.")
        setup_admin(name,email,password)
        print("Administrador criado. Agora execute o servidor.")
    except (ValueError,Exception) as exc:
        print(f"Não foi possível configurar: {exc}")
        raise SystemExit(1)
