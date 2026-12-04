// sdks/ios/ArchAgentClient.swift
import Foundation

public class ArchAgentClient {
    public let apiUrl: String
    public let conversationId: String

    public init(apiUrl: String, conversationId: String? = nil) {
        self.apiUrl = apiUrl
        self.conversationId = conversationId ?? "ios-\(Int(Date().timeIntervalSince1970))"
    }

    public func sendMessage(_ message: String, completion: @escaping (Result<String, Error>) -> Void) {
        guard let url = URL(string: "\(apiUrl)/api/chat") else { return }

        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")

        let body: [String: Any] = [
            "conversation_id": conversationId,
            "message": message,
            "customer_info": ["channel": "mobile_ios"]
        ]

        request.httpBody = try? JSONSerialization.data(withJSONObject: body)

        URLSession.shared.dataTask(with: request) { data, _, error in
            if let error = error {
                completion(.failure(error))
                return
            }
            guard let data = data,
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let reply = json["reply"] as? String else {
                completion(.failure(NSError(domain: "ArchAgent", code: -1, userInfo: [NSLocalizedDescriptionKey: "Invalid response"])))
                return
            }
            completion(.success(reply))
        }.resume()
    }
}
