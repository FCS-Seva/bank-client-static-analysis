from collections import deque
from collections.abc import Callable
from threading import Lock

from ru.hse.Account import Account
from ru.hse.IAccountDataSource import IAccountDataSource
from ru.hse.IAuthorizationSource import IAuthorizationSource
from ru.hse.OperationException import OperationException
from ru.hse.OperationResponse import OperationResponse


class AccountManager:
    def __init__(
        self,
        serv: IAuthorizationSource | None,
        server_accounts_data: IAccountDataSource | None,
    ):
        self.exceptions_list: deque[OperationException] = deque()
        self.accounts_lock = Lock()
        self.exceptions_lock = Lock()
        self.active_accounts: dict[str, Account] = {}
        self.init(serv, server_accounts_data)

    @staticmethod
    def get_encoded_password(password: str | None = None) -> str | None:
        return f"encoded_{password}" if password else None

    def init(
        self,
        auth_source: IAuthorizationSource | None,
        data_source: IAccountDataSource | None,
    ) -> None:
        if hasattr(self, "server_auth_data"):
            raise OperationException(
                OperationResponse(OperationResponse.ALREADY_INITIATED)
            )
        if auth_source is None or data_source is None:
            raise OperationException(OperationResponse(OperationResponse.NULL_ARGUMENT))
        self.server_auth_data = auth_source
        self.server_accounts_data = data_source

    def register(self, login: str | None, password: str | None) -> Account | None:
        return self._authenticate(
            login, password, self.call_register, OperationResponse.ALREADY_INITIATED
        )

    def login(self, login: str | None, password: str | None) -> Account | None:
        return self._authenticate(
            login, password, self.call_login, OperationResponse.ALREADY_LOGGED
        )

    def _authenticate(
        self,
        login: str | None,
        password: str | None,
        request: Callable[[str, str], OperationResponse],
        duplicate_code: int,
    ) -> Account | None:
        encoded = self.get_encoded_password(password)
        if not login or encoded is None:
            self.register_exception(
                OperationException(OperationResponse(OperationResponse.NULL_ARGUMENT))
            )
            return None
        with self.accounts_lock:
            active = self.active_accounts.get(login)
            if active is not None:
                session = (
                    active.active_session
                    if duplicate_code == OperationResponse.ALREADY_LOGGED
                    else None
                )
                self.register_exception(
                    OperationException(OperationResponse(duplicate_code, session))
                )
                return None
            response = request(login, encoded)
            if response.code == OperationResponse.SUCCEED and isinstance(
                response.body, Account
            ):
                self.active_accounts[login] = response.body
                return response.body
            self.register_exception(OperationException(response))
            return None

    def _account_response(
        self,
        login: str,
        response: OperationResponse,
        allowed_errors: tuple[int, ...],
    ) -> OperationResponse:
        if response.code in allowed_errors:
            return response
        session = response.body
        if response.code == OperationResponse.SUCCEED and isinstance(session, int):
            account = Account(login)
            account.active_session = session
            account.init_data_storage(self.server_accounts_data)
            return OperationResponse(OperationResponse.SUCCEED, account)
        return OperationResponse(OperationResponse.INCORRECT_RESPONSE, response)

    def call_register(self, login: str, password: str) -> OperationResponse:
        return self._account_response(
            login,
            self.server_auth_data.register(login, password),
            (
                OperationResponse.CONNECTION_ERROR,
                OperationResponse.UNDEFINED_ERROR,
                OperationResponse.ALREADY_INITIATED,
                OperationResponse.ALREADY_LOGGED,
            ),
        )

    def call_login(self, login: str, password: str) -> OperationResponse:
        return self._account_response(
            login,
            self.server_auth_data.login(login, password),
            (
                OperationResponse.CONNECTION_ERROR,
                OperationResponse.UNDEFINED_ERROR,
                OperationResponse.NO_USER_INCORRECT_PASSWORD,
                OperationResponse.ALREADY_LOGGED,
            ),
        )

    def call_logout(self, account: Account) -> OperationResponse:
        session = account.get_active_session()
        if session is None:
            return OperationResponse(OperationResponse.NOT_LOGGED)
        response = self.server_auth_data.logout(account.get_login(), session)
        if response.code in (
            OperationResponse.SUCCEED,
            OperationResponse.CONNECTION_ERROR,
            OperationResponse.UNDEFINED_ERROR,
            OperationResponse.NOT_LOGGED,
            OperationResponse.INCORRECT_SESSION,
        ):
            return response
        return OperationResponse(OperationResponse.INCORRECT_RESPONSE, response)

    def logout(self, account: Account | None) -> bool:
        if account is None or not account.get_login():
            self.register_exception(
                OperationException(OperationResponse(OperationResponse.NULL_ARGUMENT))
            )
            return False
        login = account.get_login()
        with self.accounts_lock:
            active = self.active_accounts.get(login)
            if active is None:
                self.register_exception(
                    OperationException(OperationResponse(OperationResponse.NOT_LOGGED))
                )
                return False
            response = self.call_logout(active)
            if response.code != OperationResponse.SUCCEED:
                self.register_exception(OperationException(response))
                return False
            del self.active_accounts[login]
            return True

    def register_exception(self, exception: OperationException) -> None:
        with self.exceptions_lock:
            self.exceptions_list.append(exception)

    def get_exceptions(self) -> list[OperationException]:
        with self.exceptions_lock:
            return list(self.exceptions_list)
